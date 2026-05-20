"""
Enterprise file processing pipeline.
Handles PDF, Excel, CSV, and DOCX with table extraction,
schema inference, chunking, and metadata generation.
"""
import asyncio
import hashlib
import math
import re
import time
import unicodedata
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

import chardet
import pandas as pd
import pdfplumber
import structlog
from openpyxl import load_workbook
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_context
from app.core.redis import CacheService, get_redis
from app.models import DataRow, Document, DocumentChunk, DocumentStatus, DocumentType

logger = structlog.get_logger(__name__)

_processing_semaphore: Optional[asyncio.Semaphore] = None
_processing_tasks: set[asyncio.Task] = set()
_worker_tasks: set[asyncio.Task] = set()
_stop_workers = asyncio.Event()


def _get_processing_semaphore() -> asyncio.Semaphore:
    """Create the per-process document processing limiter lazily."""
    global _processing_semaphore
    if _processing_semaphore is None:
        _processing_semaphore = asyncio.Semaphore(max(1, settings.DOCUMENT_PROCESSING_CONCURRENCY))
    return _processing_semaphore


async def process_document_in_background(document_id: UUID) -> None:
    """Run one document through the processor without letting uploads stampede CPU/RAM."""
    async with _get_processing_semaphore():
        await FileProcessingPipeline().process(document_id)


def _enqueue_local_processing(document_id: UUID) -> None:
    """Fallback local scheduling when Redis is unavailable."""
    task = asyncio.create_task(process_document_in_background(document_id))
    _processing_tasks.add(task)

    def _cleanup(done_task: asyncio.Task) -> None:
        _processing_tasks.discard(done_task)
        try:
            done_task.result()
        except Exception as e:
            logger.error("Document background task failed", document_id=str(document_id), error=str(e))

    task.add_done_callback(_cleanup)


async def enqueue_document_processing(document_id: UUID) -> None:
    """Queue a document for background workers, falling back to local tasks."""
    try:
        redis = await get_redis()
        await redis.rpush(settings.REDIS_DOCUMENT_QUEUE_KEY, str(document_id))
    except Exception as e:
        logger.warning("Redis queue unavailable, using local processing", document_id=str(document_id), error=str(e))
        _enqueue_local_processing(document_id)


async def _document_worker(worker_id: int) -> None:
    """Redis-backed background worker for document processing."""
    logger.info("Document worker started", worker_id=worker_id)
    while not _stop_workers.is_set():
        try:
            redis = await get_redis()
            item = await redis.blpop(settings.REDIS_DOCUMENT_QUEUE_KEY, timeout=2)
            if not item:
                continue

            _, raw_document_id = item
            document_id = UUID(raw_document_id)
            lock_key = f"documents:processing-lock:{document_id}"
            if not await redis.set(lock_key, str(worker_id), ex=settings.DOCUMENT_PROCESSING_LOCK_TTL, nx=True):
                logger.info("Document processing already locked", document_id=str(document_id))
                continue
            try:
                await process_document_in_background(document_id)
            finally:
                await redis.delete(lock_key)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Document worker iteration failed", worker_id=worker_id, error=str(e))
            await asyncio.sleep(1)


async def start_document_workers() -> None:
    """Start API-local background workers. Scale horizontally by running more backend replicas."""
    if _worker_tasks:
        return
    _stop_workers.clear()
    for worker_id in range(max(1, settings.DOCUMENT_PROCESSING_CONCURRENCY)):
        task = asyncio.create_task(_document_worker(worker_id))
        _worker_tasks.add(task)


async def stop_document_workers() -> None:
    """Stop document workers cleanly during shutdown."""
    _stop_workers.set()
    for task in list(_worker_tasks):
        task.cancel()
    if _worker_tasks:
        await asyncio.gather(*_worker_tasks, return_exceptions=True)
    _worker_tasks.clear()


async def enqueue_unfinished_documents() -> int:
    """Resume documents left pending/processing after an app restart."""
    async with get_db_context() as db:
        result = await db.execute(
            select(Document.id).where(
                Document.status.in_([DocumentStatus.PENDING, DocumentStatus.PROCESSING])
            )
        )
        document_ids = list(result.scalars().all())

    for document_id in document_ids:
        await enqueue_document_processing(document_id)

    return len(document_ids)


# ─── Text Chunker ──────────────────────────────────────────────

class TextChunker:
    """
    Splits text into overlapping chunks for RAG ingestion.
    Uses sentence-aware splitting to preserve context.
    """

    def __init__(
        self,
        chunk_size: int = settings.RAG_CHUNK_SIZE,
        chunk_overlap: int = settings.RAG_CHUNK_OVERLAP,
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk(self, text: str) -> list[str]:
        """Split text into overlapping chunks."""
        if not text or not text.strip():
            return []

        # Split on paragraph boundaries first
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        chunks: list[str] = []
        current_chunk = ""

        for para in paragraphs:
            # If paragraph itself exceeds chunk_size, split on sentences
            if len(para) > self.chunk_size:
                sentences = self._split_sentences(para)
                for sentence in sentences:
                    if len(current_chunk) + len(sentence) + 1 <= self.chunk_size:
                        current_chunk = (current_chunk + " " + sentence).strip()
                    else:
                        if current_chunk:
                            chunks.append(current_chunk)
                        current_chunk = sentence
            else:
                if len(current_chunk) + len(para) + 2 <= self.chunk_size:
                    current_chunk = (current_chunk + "\n\n" + para).strip()
                else:
                    if current_chunk:
                        chunks.append(current_chunk)
                    current_chunk = para

        if current_chunk:
            chunks.append(current_chunk)

        # Apply overlap: prepend tail of previous chunk to next chunk
        if self.chunk_overlap > 0 and len(chunks) > 1:
            overlapped = [chunks[0]]
            for i in range(1, len(chunks)):
                prev_tail = chunks[i - 1][-self.chunk_overlap:]
                overlapped.append(prev_tail + " " + chunks[i])
            return overlapped

        return chunks

    def _split_sentences(self, text: str) -> list[str]:
        """Simple sentence splitter (handles Arabic + English)."""
        import re
        # Split on sentence-ending punctuation
        sentences = re.split(r'(?<=[.!?؟।])\s+', text)
        return [s.strip() for s in sentences if s.strip()]


# ─── PDF Processor ─────────────────────────────────────────────

class PDFProcessor:
    """Extract text and tables from PDF files using pdfplumber."""

    def __init__(self, chunker: TextChunker):
        self.chunker = chunker

    def _unique_headers(self, headers: list[Any]) -> list[str]:
        """Return stable, non-empty, unique table headers."""
        seen: dict[str, int] = {}
        unique: list[str] = []
        for idx, header in enumerate(headers):
            name = str(header).strip() if header is not None else ""
            if not name:
                name = f"column_{idx + 1}"
            count = seen.get(name, 0)
            seen[name] = count + 1
            unique.append(name if count == 0 else f"{name}_{count + 1}")
        return unique

    def process(self, file_path: Path) -> dict[str, Any]:
        """
        Extract content from PDF.
        Returns: {text, tables, page_count, chunks}
        """
        all_text = []
        all_tables: list[dict] = []
        page_count = 0

        try:
            with pdfplumber.open(file_path) as pdf:
                page_count = len(pdf.pages)

                for page_num, page in enumerate(pdf.pages, start=1):
                    # Extract text
                    page_text = page.extract_text(x_tolerance=3, y_tolerance=3)
                    if page_text:
                        all_text.append(f"[Page {page_num}]\n{page_text}")

                    # Table extraction is much slower than text extraction, so keep it opt-in.
                    if settings.PDF_EXTRACT_TABLES and page_num <= settings.PDF_MAX_TABLE_PAGES:
                        tables = page.extract_tables()
                        for tbl_idx, table in enumerate(tables):
                            if not table or len(table) < 2:
                                continue
                            headers = self._unique_headers(table[0])
                            rows = []
                            for row in table[1:]:
                                cells = list(row or [])
                                cells.extend([None] * max(0, len(headers) - len(cells)))
                                rows.append(dict(zip(headers, cells)))
                            all_tables.append({
                                "page": page_num,
                                "table_index": tbl_idx,
                                "headers": headers,
                                "row_count": len(rows),
                                "data": rows,
                            })

        except Exception as e:
            logger.error("PDF extraction failed", error=str(e))
            raise

        full_text = "\n\n".join(all_text)
        chunks = self.chunker.chunk(full_text)

        return {
            "text": full_text,
            "tables": all_tables,
            "page_count": page_count,
            "chunks": chunks,
        }


# ─── Excel Processor ───────────────────────────────────────────

class ExcelProcessor:
    """Extract structured data from Excel files using pandas + openpyxl."""

    MONTH_NAMES = {
        "يناير",
        "فبراير",
        "مارس",
        "أبريل",
        "ابريل",
        "مايو",
        "يونيو",
        "يوليو",
        "اغسطس",
        "أغسطس",
        "سبتمبر",
        "اكتوبر",
        "أكتوبر",
        "نوفمبر",
        "ديسمبر",
    }

    def process(self, file_path: Path) -> dict[str, Any]:
        """
        Extract all sheets from Excel file.
        Returns: {sheets, row_count, column_count, schema, text_repr, chunks}
        """
        sheets_data: dict[str, Any] = {}
        total_rows = 0
        max_cols = 0
        chunks: list[str] = []
        workbook_schema: list[dict] = []

        try:
            workbook = load_workbook(filename=file_path, read_only=True, data_only=True)
            try:
                for sheet_name in workbook.sheetnames:
                    try:
                        raw_df, sheet_row_count = self._load_sheet_preview(
                            workbook,
                            sheet_name,
                            sample_rows=settings.EXCEL_SAMPLE_ROW_LIMIT,
                        )
                        structured = self._parse_arabic_monthly_channel_report(raw_df, sheet_name)
                        if structured:
                            df = structured["dataframe"]
                            sheet_chunks = structured["chunks"]
                            metadata = structured["metadata"]
                        else:
                            report_table = self._parse_report_table(raw_df, sheet_name)
                            if report_table:
                                df = report_table["dataframe"]
                                metadata = report_table["metadata"]
                                sheet_chunks = None
                            else:
                                df = self._clean_dataframe(raw_df)
                                metadata = {"format": "standard_table"}
                                sheet_chunks = None

                        total_rows += sheet_row_count
                        max_cols = max(max_cols, len(df.columns))

                        schema = self._infer_schema(df.head(settings.SCHEMA_INFERENCE_MAX_ROWS))
                        stored_df = df.head(settings.MAX_STORED_ROWS_PER_SHEET)
                        rows = stored_df.to_dict(orient="records")
                        workbook_schema.append({
                            "sheet": sheet_name,
                            "row_count": sheet_row_count,
                            "columns": list(df.columns),
                            "schema": schema,
                            "metadata": metadata,
                        })

                        metadata["kpis"] = self._extract_sheet_kpis(df)
                        sheets_data[sheet_name] = {
                            "row_count": sheet_row_count,
                            "stored_row_count": len(rows),
                            "columns": list(df.columns),
                            "schema": schema,
                            "rows": rows,
                            "metadata": metadata,
                        }

                        if sheet_chunks is None:
                            if sheet_row_count > settings.EXCEL_SUMMARY_ROW_THRESHOLD:
                                sheet_chunks = self._build_tabular_summary_chunks(
                                    sheet_name,
                                    df,
                                    schema,
                                    row_count=sheet_row_count,
                                )
                            else:
                                sheet_chunks = self._build_tabular_chunks(
                                    sheet_name,
                                    df,
                                    schema,
                                    row_count=sheet_row_count,
                                )

                        summary_chunks = self._build_sheet_summary_chunks(
                            sheet_name,
                            df,
                            schema,
                            metadata,
                            row_count=sheet_row_count,
                        )
                        chunks.extend(summary_chunks + sheet_chunks)
                    except Exception as e:
                        logger.warning("Sheet processing failed", sheet=sheet_name, error=str(e))
            finally:
                workbook.close()
        except Exception as e:
            logger.error("Excel open failed", error=str(e), filename=str(file_path))
            raise

        if not sheets_data:
            raise ValueError("No readable sheets found in Excel workbook")

        return {
            "sheets": sheets_data,
            "row_count": total_rows,
            "column_count": max_cols,
            "sheet_count": len(sheets_data),
            "schema": workbook_schema,
            "chunks": chunks,
        }

    def _get_excel_sheet_names(self, file_path: Path) -> list[str]:
        """Load workbook sheet names without reading full sheet contents."""
        workbook = load_workbook(filename=file_path, read_only=True, data_only=True)
        try:
            return workbook.sheetnames
        finally:
            workbook.close()

    def _load_sheet_preview(
        self,
        workbook: Any,
        sheet_name: str,
        sample_rows: int = 1000,
    ) -> tuple[pd.DataFrame, int]:
        """Load a limited sheet preview using openpyxl streaming and return estimated row count."""
        worksheet = workbook[sheet_name]
        rows: list[list[Any]] = []
        for row in worksheet.iter_rows(max_row=sample_rows, values_only=True):
            rows.append(list(row))

        if not rows:
            return pd.DataFrame(), 0

        df = pd.DataFrame(rows)
        df = df.where(pd.notna(df), None)
        row_count = int(worksheet.max_row or len(rows))
        return df, row_count

    def _parse_arabic_monthly_channel_report(
        self,
        raw_df: pd.DataFrame,
        sheet_name: str,
    ) -> Optional[dict[str, Any]]:
        """Normalize Arabic monthly channel crosstab reports into analyzable rows."""
        normalized = raw_df.where(pd.notna(raw_df), None)
        month_row_indices: list[int] = []
        total_row_index: Optional[int] = None

        for row_idx, row in normalized.iterrows():
            first_value = self._cell_text(row.iloc[0])
            if first_value in self.MONTH_NAMES:
                month_row_indices.append(row_idx)
            elif first_value == "المجموع بحسب القناة":
                total_row_index = row_idx

        if len(month_row_indices) < 3:
            return None

        first_month_row = min(month_row_indices)
        header_rows = normalized.iloc[:first_month_row]
        filled_header_rows = header_rows.ffill(axis=1)
        title = self._detect_report_title(header_rows)
        group_header_idx = max(first_month_row - 3, 0)
        sub_header_idx = max(first_month_row - 2, 0)
        metric_header_idx = max(first_month_row - 1, 0)

        column_specs: list[dict[str, str]] = []
        for col_idx in range(1, normalized.shape[1]):
            channel = self._cell_text(filled_header_rows.iat[group_header_idx, col_idx])
            sub_channel = self._cell_text(filled_header_rows.iat[sub_header_idx, col_idx])
            metric = self._cell_text(filled_header_rows.iat[metric_header_idx, col_idx])
            if not channel and not sub_channel and not metric:
                continue

            is_total_col = (
                "الإجمالي" in channel
                or "الاجمالي" in channel
                or "الإجمالي" in sub_channel
                or "الاجمالي" in sub_channel
            )
            if is_total_col:
                column_specs.append({
                    "col_idx": col_idx,
                    "channel": "الإجمالي",
                    "sub_channel": "العدد الإجمالي بحسب الشهور",
                    "metric": "عدد الطلبات",
                    "column_name": "الإجمالي - العدد الإجمالي بحسب الشهور",
                })
                continue

            if not sub_channel or sub_channel == title:
                sub_channel = channel
            if not channel or channel == title:
                channel = sub_channel
            if not metric or metric == title:
                metric = "عدد الطلبات"
            if not channel and not sub_channel:
                continue

            column_specs.append({
                "col_idx": col_idx,
                "channel": channel,
                "sub_channel": sub_channel,
                "metric": metric,
                "column_name": f"{channel} - {sub_channel}",
            })

        if not column_specs:
            return None

        records: list[dict[str, Any]] = []
        for row_idx in month_row_indices:
            month = self._cell_text(normalized.iat[row_idx, 0])
            month_total = None
            for spec in column_specs:
                value = self._parse_number(normalized.iat[row_idx, spec["col_idx"]])
                if spec["channel"] == "الإجمالي":
                    month_total = value
                    break

            for spec in column_specs:
                value = self._parse_number(normalized.iat[row_idx, spec["col_idx"]])
                records.append({
                    "نوع_السجل": "شهري",
                    "الشهر": month,
                    "القناة": spec["channel"],
                    "القناة_الفرعية": spec["sub_channel"],
                    "المؤشر": spec["metric"],
                    "عدد_الطلبات": value,
                    "الإجمالي_الشهري": month_total,
                })

        if total_row_index is not None:
            for spec in column_specs:
                value = self._parse_number(normalized.iat[total_row_index, spec["col_idx"]])
                records.append({
                    "نوع_السجل": "مجموع القناة",
                    "الشهر": "المجموع بحسب القناة",
                    "القناة": spec["channel"],
                    "القناة_الفرعية": spec["sub_channel"],
                    "المؤشر": spec["metric"],
                    "عدد_الطلبات": value,
                    "الإجمالي_الشهري": None,
                })

        wide_records: list[dict[str, Any]] = []
        for row_idx in month_row_indices:
            month = self._cell_text(normalized.iat[row_idx, 0])
            wide_record = {"الشهر": month}
            for spec in column_specs:
                wide_record[spec["column_name"]] = self._parse_number(
                    normalized.iat[row_idx, spec["col_idx"]]
                )
            wide_records.append(wide_record)

        df = pd.DataFrame(records)
        metadata = {
            "format": "arabic_monthly_channel_report",
            "title": title,
            "month_count": len(month_row_indices),
            "channels": sorted({spec["channel"] for spec in column_specs}),
            "wide_month_rows": wide_records,
        }
        chunks = self._build_arabic_monthly_report_chunks(sheet_name, metadata, records)
        return {"dataframe": df, "metadata": metadata, "chunks": chunks}

    def _parse_report_table(
        self,
        raw_df: pd.DataFrame,
        sheet_name: str,
    ) -> Optional[dict[str, Any]]:
        """
        Normalize government-style Excel reports with title rows, merged headers,
        and multi-row headers into a clean table.
        """
        normalized = raw_df.where(pd.notna(raw_df), None)
        normalized = normalized.dropna(how="all").dropna(axis=1, how="all")
        if normalized.empty or normalized.shape[1] < 2:
            return None

        header_idx = self._detect_header_row(normalized)
        if header_idx is None:
            return None

        title = self._detect_sheet_title(normalized.iloc[:header_idx])
        header_start = self._detect_header_start(normalized, header_idx)
        header_rows = normalized.iloc[header_start : header_idx + 1].ffill(axis=1)
        columns = self._build_multirow_columns(header_rows, title)

        data = normalized.iloc[header_idx + 1 :].copy()
        data = data.iloc[:, : len(columns)]
        data.columns = columns
        data = self._clean_dataframe(data)
        data = data[data.apply(lambda row: any(str(value).strip() for value in row), axis=1)]

        if data.empty:
            return None

        metadata = {
            "format": "report_table",
            "title": title,
            "sheet_name": sheet_name,
            "header_row": int(header_idx),
            "header_rows": int(header_idx - header_start + 1),
        }
        return {"dataframe": data, "metadata": metadata}

    def _detect_header_row(self, df: pd.DataFrame) -> Optional[int]:
        """Find the row most likely to contain column labels."""
        best_idx: Optional[int] = None
        best_score = 0.0

        for row_idx in range(min(len(df), 30)):
            row = df.iloc[row_idx]
            values = [self._cell_text(value) for value in row.tolist()]
            non_empty = [value for value in values if value]
            if len(non_empty) < 2:
                continue

            next_rows = df.iloc[row_idx + 1 : row_idx + 4]
            if next_rows.empty:
                continue

            next_counts = [
                sum(1 for value in next_row.tolist() if self._cell_text(value))
                for _, next_row in next_rows.iterrows()
            ]
            if not next_counts or max(next_counts) < 2:
                continue

            numeric_ratio = sum(1 for value in non_empty if self._looks_numeric(value)) / len(non_empty)
            text_ratio = 1 - numeric_ratio
            score = len(non_empty) + (max(next_counts) * 0.5) + (text_ratio * 2)

            if score > best_score:
                best_score = score
                best_idx = row_idx

        return best_idx

    def _detect_header_start(self, df: pd.DataFrame, header_idx: int) -> int:
        """Include nearby group-header rows above the detected label row."""
        start = header_idx
        for row_idx in range(header_idx - 1, max(header_idx - 4, -1), -1):
            values = [self._cell_text(value) for value in df.iloc[row_idx].tolist()]
            non_empty = [value for value in values if value]
            if len(non_empty) < 2:
                if (
                    len(non_empty) == 1
                    and row_idx == header_idx - 1
                    and not values[0]
                    and len(non_empty[0]) < 80
                ):
                    start = row_idx
                    continue
                break
            numeric_ratio = sum(1 for value in non_empty if self._looks_numeric(value)) / len(non_empty)
            if numeric_ratio > 0.5:
                break
            start = row_idx
        return start

    def _build_multirow_columns(self, header_rows: pd.DataFrame, title: str = "") -> list[str]:
        """Combine one or more header rows into stable, unique column names."""
        columns: list[str] = []
        seen: dict[str, int] = {}

        for col_idx in range(header_rows.shape[1]):
            parts: list[str] = []
            for row_idx in range(header_rows.shape[0]):
                value = self._cell_text(header_rows.iat[row_idx, col_idx])
                if not value or value == title or value in parts:
                    continue
                parts.append(value)

            name = " - ".join(parts) if parts else f"Column {col_idx + 1}"
            if name in seen:
                seen[name] += 1
                name = f"{name}_{seen[name]}"
            else:
                seen[name] = 1
            columns.append(name)

        return columns

    def _detect_sheet_title(self, header_rows: pd.DataFrame) -> str:
        """Return the first substantial one-cell title above the table."""
        for _, row in header_rows.iterrows():
            values = [self._cell_text(value) for value in row.tolist()]
            non_empty = [value for value in values if value]
            if len(non_empty) == 1 and len(non_empty[0]) > 8:
                return non_empty[0]
        return ""

    def _build_arabic_monthly_report_chunks(
        self,
        sheet_name: str,
        metadata: dict[str, Any],
        records: list[dict[str, Any]],
    ) -> list[str]:
        title = metadata.get("title") or "Arabic monthly channel report"
        monthly_records = [r for r in records if r["نوع_السجل"] == "شهري"]
        total_records = [r for r in records if r["نوع_السجل"] == "مجموع القناة"]
        months = list(dict.fromkeys(r["الشهر"] for r in monthly_records))

        month_totals = {
            row["الشهر"]: row.get("الإجمالي - العدد الإجمالي بحسب الشهور")
            for row in metadata.get("wide_month_rows", [])
        }
        channel_totals = {
            f"{r['القناة']} / {r['القناة_الفرعية']}": r["عدد_الطلبات"]
            for r in total_records
        }

        chunks = [
            (
                f"Sheet: {sheet_name}\n"
                f"Report title: {title}\n"
                f"Report format: Arabic monthly channel crosstab normalized for accurate analysis\n"
                f"Months: {', '.join(months)}\n"
                f"Monthly totals: {month_totals}\n"
                f"Channel totals: {channel_totals}"
            )
        ]

        for row in metadata.get("wide_month_rows", []):
            month = row["الشهر"]
            values = " | ".join(f"{key}: {value}" for key, value in row.items() if key != "الشهر")
            chunks.append(f"Sheet: {sheet_name}\nMonth: {month}\n{values}")

        for record in total_records:
            chunks.append(
                f"Sheet: {sheet_name}\n"
                f"Channel total row: {record['الشهر']}\n"
                f"Channel: {record['القناة']}\n"
                f"Sub-channel: {record['القناة_الفرعية']}\n"
                f"Requests: {record['عدد_الطلبات']}"
            )

        return chunks

    def _detect_report_title(self, header_rows: pd.DataFrame) -> str:
        for _, row in header_rows.iterrows():
            values = [self._cell_text(value) for value in row.tolist()]
            candidates = [value for value in values if value and "إحصائيات" in value]
            if candidates:
                return candidates[0]
        return ""

    def _cell_text(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, float) and math.isnan(value):
            return ""
        return str(value).strip()

    def _parse_number(self, value: Any) -> int:
        text = self._cell_text(value)
        if not text:
            return 0
        text = text.replace(",", "").replace("٬", "").replace("\u00a0", "").strip()
        try:
            return int(float(text))
        except ValueError:
            return 0

    def _looks_numeric(self, value: Any) -> bool:
        text = self._cell_text(value)
        if not text:
            return False
        text = text.replace(",", "").replace("٬", "").replace("%", "").strip()
        try:
            float(text)
            return True
        except ValueError:
            return False

    def _clean_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalize headers and values while preserving spreadsheet content."""
        df = df.dropna(how="all").dropna(axis=1, how="all")
        df = df.where(pd.notna(df), None)
        df.columns = self._normalize_columns(df.columns)
        return df

    def _normalize_columns(self, columns: pd.Index) -> list[str]:
        normalized: list[str] = []
        seen: dict[str, int] = {}
        for idx, col in enumerate(columns, start=1):
            name = self._normalize_column_name(col, idx)
            if name in seen:
                seen[name] += 1
                name = f"{name}_{seen[name]}"
            else:
                seen[name] = 1
            normalized.append(name)
        return normalized

    def _normalize_column_name(self, column: Any, idx: int) -> str:
        raw = self._cell_text(column)
        text = unicodedata.normalize("NFKC", raw).strip()
        if not text or text.lower().startswith("unnamed:"):
            return f"column_{idx}"

        # Keep Arabic letters and ASCII alphanumerics, normalize punctuation to underscores.
        text = re.sub(r"[^\w\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\s\-]+", "", text)
        text = re.sub(r"[\s\|:,؛\-–—]+", "_", text)
        text = text.strip("_ ")
        if not text:
            return f"column_{idx}"
        if text[0].isdigit():
            text = f"col_{text}"
        return text.lower()

    def _build_tabular_chunks(
        self,
        sheet_name: str,
        df: pd.DataFrame,
        schema: list[dict],
        row_count: Optional[int] = None,
    ) -> list[str]:
        """Create row-aware chunks so spreadsheet rows remain searchable."""
        total_rows = row_count if row_count is not None else len(df)
        max_rows = min(len(df), settings.TABULAR_RAG_MAX_ROWS)
        columns = list(df.columns)
        schema_summary = "; ".join(self._format_schema_item(item) for item in schema[:20])
        header = (
            f"Sheet: {sheet_name}\n"
            f"Rows in sheet: {total_rows}\n"
            f"Columns: {', '.join(columns)}\n"
            f"Schema: {schema_summary}"
        )

        chunks = [header]
        current_lines = [header]
        current_len = len(header)

        for row_number, (_, row) in enumerate(df.head(max_rows).iterrows(), start=1):
            values = [
                f"{column}: {value}"
                for column, value in row.items()
                if str(value).strip()
            ]
            if not values:
                continue

            line = f"Sheet {sheet_name}, row {row_number}: " + " | ".join(values)
            if current_len + len(line) + 1 > settings.RAG_CHUNK_SIZE and len(current_lines) > 1:
                chunks.append("\n".join(current_lines))
                current_lines = [header, line]
                current_len = len(header) + len(line)
            else:
                current_lines.append(line)
                current_len += len(line) + 1

        if len(current_lines) > 1:
            chunks.append("\n".join(current_lines))

        if total_rows > max_rows:
            chunks.append(
                f"Sheet: {sheet_name}\nRows indexed for RAG: {max_rows} of {total_rows}. "
                "Use statistical endpoints or filters for exact full-table analysis."
            )

        return chunks

    def _build_tabular_summary_chunks(
        self,
        sheet_name: str,
        df: pd.DataFrame,
        schema: list[dict],
        row_count: Optional[int] = None,
    ) -> list[str]:
        """Create compact summary chunks for large sheets."""
        total_rows = row_count if row_count is not None else len(df)
        columns = list(df.columns)
        schema_summary = "; ".join(self._format_schema_item(item) for item in schema[:12])
        sample_lines: list[str] = []
        for row_number, (_, row) in enumerate(df.head(6).iterrows(), start=1):
            row_values = [
                f"{column}: {value}"
                for column, value in row.items()
                if str(value).strip()
            ]
            if row_values:
                sample_lines.append(f"Row {row_number}: " + " | ".join(row_values))

        summary_chunks = [
            (
                f"Sheet: {sheet_name}\n"
                f"Total rows: {total_rows}\n"
                f"Columns: {', '.join(columns)}\n"
                f"Table summary: {schema_summary}\n"
                "Large sheet optimization enabled: only top rows and summary statistics are embedded."
            )
        ]

        if sample_lines:
            summary_chunks.append(
                f"Sheet: {sheet_name}\nSample rows:\n" + "\n".join(sample_lines)
            )

        summary_chunks.append(
            "This is a summarized representation for large Arabic Excel data. "
            "Use document analytics endpoints for full data exploration."
        )

        return summary_chunks

    def _extract_sheet_kpis(self, df: pd.DataFrame) -> list[dict[str, Any]]:
        """Extract lightweight analytics KPIs from a sheet for metadata and summaries."""
        kpis: list[dict[str, Any]] = []
        if df.empty:
            return kpis

        numeric_candidates = {}
        for col in df.columns:
            series = pd.to_numeric(df[col], errors="coerce")
            non_null = series.dropna()
            if len(non_null) < max(1, len(df) * 0.15):
                continue
            numeric_candidates[col] = non_null

        if numeric_candidates:
            sorted_cols = sorted(
                numeric_candidates.items(),
                key=lambda item: float(item[1].sum()),
                reverse=True,
            )[:5]
            for col, series in sorted_cols:
                kpis.append({
                    "column": col,
                    "metric": "sum",
                    "value": float(series.sum()),
                    "description": f"Total {col} for the sheet",
                })
                kpis.append({
                    "column": col,
                    "metric": "average",
                    "value": float(series.mean()),
                    "description": f"Average {col} for the sheet",
                })
        else:
            text_columns = [col for col in df.columns if df[col].astype(str).str.strip().astype(bool).any()]
            for col in text_columns[:3]:
                top_values = (
                    df[col]
                    .astype(str)
                    .replace({"\n": " ", "\r": " "}, regex=True)
                    .str.strip()
                    .replace("", None)
                    .value_counts()
                    .head(3)
                    .to_dict()
                )
                kpis.append({
                    "column": col,
                    "metric": "top_values",
                    "value": top_values,
                    "description": f"Top values for {col}",
                })

        return kpis

    def _build_sheet_summary_chunks(
        self,
        sheet_name: str,
        df: pd.DataFrame,
        schema: list[dict],
        metadata: dict[str, Any],
        row_count: Optional[int] = None,
    ) -> list[str]:
        """Build AI-friendly summary chunks for a sheet to store in Qdrant."""
        total_rows = row_count if row_count is not None else len(df)
        column_names = list(df.columns)
        kpis = metadata.get("kpis", [])
        key_metrics = []
        for kpi in kpis[:3]:
            value = kpi.get("value")
            if isinstance(value, dict):
                value = ", ".join(f"{k}: {v}" for k, v in value.items())
            key_metrics.append(f"{kpi['metric']}({kpi['column']}): {value}")

        summary_entry = [
            f"Sheet: {sheet_name}",
            f"Rows: {total_rows}",
            f"Columns: {', '.join(column_names[:10])}",
            f"Column count: {len(column_names)}",
        ]
        if key_metrics:
            summary_entry.append("KPIs: " + "; ".join(key_metrics))
        if len(column_names) > 10:
            summary_entry.append("Displayed first 10 columns only.")

        sample_rows = []
        for row_number, (_, row) in enumerate(df.head(3).iterrows(), start=1):
            row_values = [
                f"{column}: {self._cell_text(row[column])}"
                for column in column_names[:6]
                if self._cell_text(row[column])
            ]
            if row_values:
                sample_rows.append(f"Row {row_number}: " + " | ".join(row_values))

        if sample_rows:
            summary_entry.append("Sample rows:")
            summary_entry.extend(sample_rows)

        summary_chunk = (
            "Sheet: " + sheet_name + "\n"
            + "\n".join(summary_entry)
            + "\nThis summary is optimized for AI semantic search and highlights structured analytics metadata."
        )
        return [summary_chunk]

    def _format_schema_item(self, item: dict) -> str:
        """Compact schema summary for RAG context."""
        column = item["column"]
        dtype = item["dtype"]
        stats = item.get("stats", {})
        if dtype == "numeric":
            return (
                f"{column} (numeric"
                f", sum={stats.get('sum')}"
                f", mean={stats.get('mean')}"
                f", min={stats.get('min')}"
                f", max={stats.get('max')})"
            )
        top_values = stats.get("top_values", {})
        if top_values:
            return f"{column} (text, top_values={top_values})"
        return f"{column} ({dtype})"

    def _infer_schema(self, df: pd.DataFrame) -> list[dict]:
        """Infer column data types and statistics."""
        schema = []
        for col in df.columns:
            # Try numeric conversion
            numeric_series = pd.to_numeric(df[col], errors="coerce")
            if numeric_series.notna().sum() > len(df) * 0.7:
                dtype = "numeric"
                stats = {
                    "min": numeric_series.min(),
                    "max": numeric_series.max(),
                    "mean": numeric_series.mean(),
                    "sum": numeric_series.sum(),
                    "null_count": int(numeric_series.isna().sum()),
                }
            else:
                dtype = "text"
                stats = {
                    "unique_count": int(df[col].nunique()),
                    "null_count": int(df[col].isna().sum()),
                    "top_values": df[col].value_counts().head(5).to_dict(),
                }

            schema.append({
                "column": col,
                "dtype": dtype,
                "stats": {k: (float(v) if hasattr(v, "item") else v) for k, v in stats.items()},
            })
        return schema


# ─── CSV Processor ─────────────────────────────────────────────

class CSVProcessor:
    """Extract structured data from CSV files with encoding detection."""

    def process(self, file_path: Path) -> dict[str, Any]:
        """Extract CSV data with automatic encoding detection."""
        # Detect encoding
        with open(file_path, "rb") as f:
            raw = f.read(100_000)
            encoding = chardet.detect(raw).get("encoding", "utf-8") or "utf-8"

        try:
            df = pd.read_csv(file_path, encoding=encoding, dtype=str)
        except Exception:
            df = pd.read_csv(file_path, encoding="latin-1", dtype=str)

        df = df.dropna(how="all").fillna("")
        excel_proc = ExcelProcessor()
        df = excel_proc._clean_dataframe(df)
        schema = excel_proc._infer_schema(df.head(settings.SCHEMA_INFERENCE_MAX_ROWS))
        chunks = excel_proc._build_tabular_chunks("CSV", df, schema)

        return {
            "row_count": len(df),
            "column_count": len(df.columns),
            "columns": list(df.columns),
            "schema": schema,
            "rows": df.head(settings.MAX_STORED_ROWS_PER_SHEET).to_dict(orient="records"),
            "chunks": chunks,
        }


# ─── Main Pipeline ─────────────────────────────────────────────

class FileProcessingPipeline:
    """
    Orchestrates the full file processing workflow:
    1. Detect file type
    2. Extract text/tables/data
    3. Store structured rows to PostgreSQL
    4. Chunk text for RAG
    5. Generate embeddings and upsert to Qdrant
    """

    def __init__(self):
        self.chunker = TextChunker()
        self.pdf_processor = PDFProcessor(self.chunker)
        self.excel_processor = ExcelProcessor()
        self.csv_processor = CSVProcessor()

    async def process(self, document_id: UUID) -> None:
        """
        Main async entry point. Updates document status throughout.
        Called as a background task after upload.
        """
        start_time = time.time()

        async with get_db_context() as db:
            doc = await db.get(Document, document_id)
            if not doc:
                logger.error("Document not found", document_id=str(document_id))
                return

            try:
                # Mark as processing
                doc.status = DocumentStatus.PROCESSING
                doc.error_message = None
                doc.processing_progress = 10
                await db.flush()
                await db.commit()
                await self._cache_document_status(doc, DocumentStatus.PROCESSING)

                # Reprocessing should replace old extracted rows/chunks.
                await db.execute(delete(DataRow).where(DataRow.document_id == document_id))
                await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
                try:
                    from app.pipelines.rag_pipeline import get_qdrant_client
                    qdrant = await get_qdrant_client()
                    await qdrant.delete_document_points(str(document_id))
                except Exception as e:
                    logger.warning("Existing Qdrant points cleanup failed", document_id=str(document_id), error=str(e))

                file_path = Path(doc.file_path)
                if not file_path.exists():
                    raise FileNotFoundError(f"File not found: {file_path}")

                # ── Extract content ──
                extracted = await self._extract(doc.file_type, file_path)
                # Extraction done — update progress
                try:
                    doc.processing_progress = 25
                    await self._cache_document_status(doc, DocumentStatus.PROCESSING)
                except Exception:
                    pass

                # ── Store structured rows ──
                if "rows" in extracted:
                    await self._store_rows(db, document_id, extracted)
                elif "sheets" in extracted:
                    for sheet_name, sheet_data in extracted["sheets"].items():
                        await self._store_rows(db, document_id, sheet_data, sheet_name)
                doc.processing_progress = 35
                await self._cache_document_status(doc, DocumentStatus.PROCESSING)

                # ── Store chunks in PostgreSQL ──
                chunks = extracted.get("chunks", [])
                chunk_records = []
                chunk_insert_rows = []
                for idx, chunk_text in enumerate(chunks):
                    chunk_id = uuid.uuid4()
                    chunk_metadata = {
                        "doc_type": doc.file_type.value,
                        "language": doc.language,
                    }
                    sheet_name = self._extract_chunk_sheet_name(chunk_text)
                    if sheet_name:
                        chunk_metadata["sheet_name"] = sheet_name
                        chunk_metadata["source_type"] = "spreadsheet"

                    chunk = DocumentChunk(
                        id=chunk_id,
                        document_id=document_id,
                        chunk_index=idx,
                        content=chunk_text,
                        chunk_metadata=chunk_metadata,
                    )
                    chunk_records.append(chunk)
                    chunk_insert_rows.append({
                        "id": chunk_id,
                        "document_id": document_id,
                        "chunk_index": idx,
                        "content": chunk_text,
                        "chunk_metadata": chunk_metadata,
                    })
                if chunk_insert_rows:
                    await db.execute(insert(DocumentChunk), chunk_insert_rows)
                    await db.flush()
                doc.processing_progress = 60
                await self._cache_document_status(doc, DocumentStatus.PROCESSING)

                # ── Generate embeddings and index in Qdrant ──
                if chunks:
                    await self._index_in_qdrant(doc, chunk_records, chunks)
                doc.processing_progress = 85
                await self._cache_document_status(doc, DocumentStatus.PROCESSING)

                # ── Update document metadata ──
                doc.status = DocumentStatus.READY
                doc.processing_progress = 100
                doc.chunk_count = len(chunks)
                doc.page_count = extracted.get("page_count")
                doc.row_count = extracted.get("row_count")
                doc.column_count = extracted.get("column_count")
                doc.summary, doc.summary_ar = self._build_document_summary(extracted)
                doc.schema_info = self._json_safe({
                    "schema": extracted.get("schema", extracted.get("columns")),
                    "tables": len(extracted.get("tables", [])),
                    "sheet_count": extracted.get("sheet_count"),
                })
                doc.processing_time_seconds = round(time.time() - start_time, 2)
                await db.flush()
                await self._cache_document_status(doc, DocumentStatus.READY)
                await self._invalidate_owner_cache(str(doc.owner_id))

                logger.info(
                    "Document processed successfully",
                    document_id=str(document_id),
                    chunks=len(chunks),
                    duration=doc.processing_time_seconds,
                )

            except Exception as e:
                logger.error("Document processing failed", document_id=str(document_id), error=str(e))
                await db.rollback()
                failed_doc = await db.get(Document, document_id)
                if failed_doc:
                    failed_doc.status = DocumentStatus.FAILED
                    failed_doc.processing_progress = 0
                    failed_doc.error_message = str(e)[:1000]
                    await db.flush()
                    await self._cache_document_status(failed_doc, DocumentStatus.FAILED)
                    await self._invalidate_owner_cache(str(failed_doc.owner_id))

    async def _extract(self, file_type: DocumentType, file_path: Path) -> dict:
        """Route to the appropriate processor based on file type."""
        loop = asyncio.get_event_loop()

        if file_type == DocumentType.PDF:
            return await loop.run_in_executor(None, self.pdf_processor.process, file_path)
        elif file_type == DocumentType.EXCEL:
            return await loop.run_in_executor(None, self.excel_processor.process, file_path)
        elif file_type == DocumentType.CSV:
            return await loop.run_in_executor(None, self.csv_processor.process, file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_type}")

    def _build_document_summary(self, extracted: dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
        """Create a compact document-level summary from extracted sheet metadata."""
        if not extracted.get("sheets"):
            return None, None

        summary_lines: list[str] = []
        for sheet_name, sheet in extracted["sheets"].items():
            row_count = sheet.get("row_count")
            col_count = len(sheet.get("columns", []))
            metadata = sheet.get("metadata", {})
            kpis = metadata.get("kpis", [])
            summary_lines.append(
                f"Sheet '{sheet_name}' has {row_count or 0} rows and {col_count} columns."
            )
            if kpis:
                top_kpi = kpis[0]
                summary_lines.append(
                    f"Top KPI: {top_kpi.get('metric')} for {top_kpi.get('column')} = {top_kpi.get('value')}.")

        document_summary = " ".join(summary_lines)
        return document_summary, document_summary

    def _extract_chunk_sheet_name(self, chunk_text: str) -> Optional[str]:
        """Pull sheet name from spreadsheet chunk headers."""
        first_line = chunk_text.splitlines()[0].strip() if chunk_text else ""
        if first_line.startswith("Sheet: "):
            return first_line.removeprefix("Sheet: ").strip() or None
        if first_line.startswith("Sheet "):
            sheet_part = first_line.removeprefix("Sheet ").split(", row ", 1)[0]
            return sheet_part.strip() or None
        return None

    def _json_safe(self, value: Any) -> Any:
        """Convert spreadsheet values into strict JSON-safe Python values."""
        if value is None:
            return None
        if isinstance(value, dict):
            return {str(key): self._json_safe(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._json_safe(item) for item in value]
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, float):
            return value if math.isfinite(value) else None

        # Normalize numpy/pandas scalar values without importing numpy directly.
        if hasattr(value, "item"):
            try:
                return self._json_safe(value.item())
            except (AttributeError, TypeError, ValueError):
                pass

        return value

    async def _store_rows(
        self,
        db: AsyncSession,
        document_id: UUID,
        data: dict,
        sheet_name: Optional[str] = None,
    ) -> None:
        """Bulk-store tabular rows to PostgreSQL."""
        rows = data.get("rows", [])[: settings.MAX_STORED_ROWS_PER_SHEET]
        batch_size = settings.DB_INSERT_BATCH_SIZE
        for i in range(0, len(rows), batch_size):
            batch = rows[i : i + batch_size]
            await db.execute(insert(DataRow), [
                {
                    "document_id": document_id,
                    "row_index": i + j,
                    "sheet_name": sheet_name,
                    "data": self._json_safe(row),
                }
                for j, row in enumerate(batch)
            ])
            await db.flush()

    async def _cache_document_status(self, doc: Document, status: DocumentStatus) -> None:
        """Publish compact status for fast UI polling."""
        processing_progress = getattr(doc, "processing_progress", None)
        try:
            cache = CacheService(await get_redis())
            await cache.set(
                f"documents:status:{doc.id}",
                {
                    "id": str(doc.id),
                    "status": status.value,
                    "row_count": doc.row_count,
                    "chunk_count": doc.chunk_count,
                    "processing_time_seconds": doc.processing_time_seconds,
                    "processing_progress": processing_progress,
                    "error_message": doc.error_message,
                },
                ttl=settings.REDIS_CACHE_TTL,
            )
        except Exception as e:
            logger.warning("Document status cache update failed", document_id=str(doc.id), error=str(e))

    async def _invalidate_owner_cache(self, owner_id: str) -> None:
        """Invalidate owner-scoped analytics cache after ingestion changes."""
        try:
            cache = CacheService(await get_redis())
            await cache.invalidate_pattern(f"{owner_id}:*")
        except Exception as e:
            logger.warning("Owner analytics cache invalidation failed", owner_id=owner_id, error=str(e))

    async def _index_in_qdrant(
        self,
        doc: Document,
        chunk_records: list[DocumentChunk],
        chunks: list[str],
    ) -> None:
        """Generate embeddings and upsert to Qdrant vector store.

        Streams embedding generation in batches and upserts each batch immediately
        to avoid holding all embeddings in memory and to provide accurate progress
        feedback to the UI.
        """
        from app.pipelines.rag_pipeline import get_embedding_service
        from app.pipelines.rag_pipeline import get_qdrant_client
        from qdrant_client.models import PointStruct

        embedding_service = get_embedding_service()
        qdrant = await get_qdrant_client()
        total = len(chunks)

        async def _progress_callback(start_idx: int, embeddings_batch: list[list[float]]):
            points_batch = []
            for offset, embedding in enumerate(embeddings_batch):
                idx = start_idx + offset
                if idx >= len(chunk_records):
                    continue
                chunk_record = chunk_records[idx]
                point_id = str(chunk_record.id)
                payload = {
                    "document_id": str(doc.id),
                    "chunk_index": chunk_record.chunk_index,
                    "language": doc.language,
                    "owner_id": str(doc.owner_id),
                    **(chunk_record.chunk_metadata or {}),
                }
                points_batch.append(PointStruct(id=point_id, vector=embedding, payload=payload))

            if points_batch:
                try:
                    await qdrant.upsert_points(str(doc.id), points_batch)
                except Exception as e:
                    logger.error("Qdrant batch upsert failed", document_id=str(doc.id), error=str(e))

            # Update cached progress (embedding + upsert step spans ~60-85%)
            try:
                progress_pct = 60 + int(25 * min(start_idx + len(embeddings_batch), total) / max(1, total))
                doc.processing_progress = progress_pct
                await self._cache_document_status(doc, DocumentStatus.PROCESSING)
            except Exception:
                pass

        try:
            await embedding_service.embed_batch_with_callback(chunks, callback=_progress_callback)
        except Exception as e:
            logger.error("Embedding generation failed", document_id=str(doc.id), error=str(e))
            # Re-raise to be handled by outer exception handler which marks the document failed
            raise
