"""
Document management API endpoints.
Handles file uploads, processing status, listing, and deletion.
"""
import asyncio
import uuid
from pathlib import Path
from typing import List, Optional

import aiofiles
import structlog
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.database import get_db
from app.core.redis import CacheService, get_redis
from app.models import Document, DocumentStatus, DocumentType
from app.pipelines.file_processor import enqueue_document_processing
from app.schemas import DocumentDetail, DocumentListItem, DocumentUploadResponse

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/documents", tags=["Documents"])

MIME_TO_TYPE = {
    "application/pdf": DocumentType.PDF,
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": DocumentType.EXCEL,
    "application/vnd.ms-excel": DocumentType.EXCEL,
    "text/csv": DocumentType.CSV,
    "application/csv": DocumentType.CSV,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": DocumentType.DOCX,
}

EXTENSION_TO_TYPE = {
    ".pdf": DocumentType.PDF,
    ".xlsx": DocumentType.EXCEL,
    ".xls": DocumentType.EXCEL,
    ".csv": DocumentType.CSV,
    ".docx": DocumentType.DOCX,
}


def _get_document_progress(document: Document) -> int:
    if document.status == DocumentStatus.READY:
        return 100
    if document.status == DocumentStatus.FAILED:
        return 0
    return 10


async def _attach_document_progress(document: Document) -> None:
    try:
        redis = await get_redis()
        cache = CacheService(redis)
        cached = await cache.get(f"documents:status:{document.id}")
        progress = cached.get("processing_progress") if cached else None
        document.processing_progress = int(progress) if isinstance(progress, int) else _get_document_progress(document)
    except Exception:
        document.processing_progress = _get_document_progress(document)


def detect_document_type(filename: str, content_type: str) -> DocumentType:
    """Detect document type from filename extension or MIME type."""
    ext = Path(filename).suffix.lower()
    if ext in EXTENSION_TO_TYPE:
        return EXTENSION_TO_TYPE[ext]
    if content_type in MIME_TO_TYPE:
        return MIME_TO_TYPE[content_type]
    raise ValueError(f"Unsupported file type: {ext} ({content_type})")


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document for processing",
)
async def upload_document(
    file: UploadFile = File(...),
    language: str = Query(default="en", pattern="^(en|ar)$"),
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a PDF, Excel, or CSV file for AI processing.
    Processing happens asynchronously in the background.
    Poll /documents/{id} for status updates.
    """
    # Detect and validate type
    try:
        doc_type = detect_document_type(file.filename or "", file.content_type or "")
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # Build upload path
    upload_dir = Path(settings.UPLOAD_DIR) / str(user.id)
    upload_dir.mkdir(parents=True, exist_ok=True)

    file_id = uuid.uuid4()
    ext = Path(file.filename or "file").suffix.lower()
    saved_filename = f"{file_id}{ext}"
    file_path = upload_dir / saved_filename

    # Stream file to disk while enforcing the upload limit.
    file_size = 0
    upload_save_start = asyncio.get_running_loop().time()
    read_chunk_size = 4 * 1024 * 1024  # fewer loop iterations; still streams

    async with aiofiles.open(file_path, "wb") as f:
        while chunk := await file.read(read_chunk_size):
            file_size += len(chunk)
            if file_size > settings.max_upload_bytes:
                await f.close()
                try:
                    file_path.unlink(missing_ok=True)
                except Exception as e:
                    logger.warning("Partial upload cleanup failed", error=str(e))
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"File size exceeds limit of {settings.MAX_UPLOAD_SIZE_MB}MB",
                )
            await f.write(chunk)

    upload_save_duration = asyncio.get_running_loop().time() - upload_save_start
    logger.info(
        "Upload saved to disk",
        document_id=str(file_id),
        user_id=str(user.id),
        size_bytes=file_size,
        save_duration_seconds=round(upload_save_duration, 4),
    )

    if file_size == 0:
        try:
            file_path.unlink(missing_ok=True)
        except Exception as e:
            logger.warning("Empty upload cleanup failed", error=str(e))
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file")

    # Create document record
    doc = Document(
        owner_id=user.id,
        filename=saved_filename,
        original_filename=file.filename or saved_filename,
        file_type=doc_type,
        file_size=file_size,
        file_path=str(file_path),
        mime_type=file.content_type or "application/octet-stream",
        status=DocumentStatus.PENDING,
        language=language,
    )
    db.add(doc)
    await db.flush()
    await db.refresh(doc)
    await db.commit()

    # Queue processing after the upload response has been prepared.
    await enqueue_document_processing(doc.id)

    logger.info(
        "Document uploaded",
        document_id=str(doc.id),
        filename=file.filename,
        size=file_size,
        user_id=str(user.id),
    )

    return DocumentUploadResponse.model_validate(doc)


@router.get(
    "",
    response_model=List[DocumentListItem],
    summary="List user's documents",
)
async def list_documents(
    status_filter: Optional[str] = Query(None, alias="status"),
    file_type: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """List all documents for the authenticated user with optional filtering."""
    query = select(Document).where(Document.owner_id == user.id)

    if status_filter:
        try:
            query = query.where(Document.status == DocumentStatus(status_filter))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status_filter}")

    if file_type:
        try:
            query = query.where(Document.file_type == DocumentType(file_type))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid file type: {file_type}")

    query = query.order_by(Document.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    docs = result.scalars().all()

    await asyncio.gather(*[_attach_document_progress(doc) for doc in docs])
    return [DocumentListItem.model_validate(d) for d in docs]


@router.get(
    "/{document_id}",
    response_model=DocumentDetail,
    summary="Get document details and processing status",
)
async def get_document(
    document_id: uuid.UUID,
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """Get full details of a document including schema and processing status."""
    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    if doc.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    await _attach_document_progress(doc)
    return DocumentDetail.model_validate(doc)


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a document",
)
async def delete_document(
    document_id: uuid.UUID,
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """Delete a document and all associated data including vector embeddings."""
    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    if doc.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    # Remove from Qdrant
    try:
        from app.pipelines.rag_pipeline import get_qdrant_client
        qdrant = await get_qdrant_client()
        await qdrant.delete_document_points(str(document_id))
    except Exception as e:
        logger.warning("Qdrant deletion failed", document_id=str(document_id), error=str(e))

    # Remove file from disk
    try:
        file_path = Path(doc.file_path)
        if file_path.exists():
            file_path.unlink()
    except Exception as e:
        logger.warning("File deletion failed", error=str(e))

    # Delete from database (cascades to chunks and data_rows)
    await db.delete(doc)

    logger.info("Document deleted", document_id=str(document_id), user_id=str(user.id))


@router.post(
    "/{document_id}/reprocess",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Re-trigger document processing",
)
async def reprocess_document(
    document_id: uuid.UUID,
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """Re-trigger processing for a failed or stuck document."""
    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    if doc.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    doc.status = DocumentStatus.PENDING
    doc.error_message = None
    await db.flush()
    await db.commit()

    await enqueue_document_processing(doc.id)

    return {"message": "Reprocessing started", "document_id": str(document_id)}
