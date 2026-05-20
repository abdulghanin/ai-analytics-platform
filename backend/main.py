"""
AI Analytics Platform - FastAPI Application Entry Point

Initializes all services on startup:
- Database tables
- Qdrant collection
- Optional embedding model warm-up
- Redis connection

Configures:
- CORS for Next.js frontend
- JWT authentication middleware
- Structured logging
- OpenAPI documentation
"""
import asyncio
import structlog
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_router
from app.core.config import settings
from app.core.database import close_db, init_db
from app.core.redis import close_redis

# Configure structured logging
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer() if settings.DEBUG else structlog.processors.JSONRenderer(),
    ]
)

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown handlers."""
    logger.info("Starting AI Analytics Platform", version=settings.APP_VERSION)

    # Initialize database
    await init_db()

    # Start Redis-backed document workers before queue recovery.
    try:
        from app.pipelines.file_processor import start_document_workers
        await start_document_workers()
    except Exception as e:
        logger.warning("Document workers failed to start", error=str(e))

    # Resume uploads that were interrupted while processing.
    try:
        from app.pipelines.file_processor import enqueue_unfinished_documents
        resumed_count = await enqueue_unfinished_documents()
        if resumed_count:
            logger.info("Queued unfinished documents", count=resumed_count)
    except Exception as e:
        logger.warning("Unfinished document recovery skipped", error=str(e))

    # Initialize Qdrant collection
    try:
        from app.pipelines.rag_pipeline import get_qdrant_client
        await get_qdrant_client()
        logger.info("Qdrant initialized")
    except Exception as e:
        logger.warning("Qdrant initialization deferred", error=str(e))

    # Warm up embedding model only when explicitly enabled. Loading BGE on CPU can
    # take long enough to make the app feel frozen during local development.
    if settings.WARM_UP_EMBEDDINGS_ON_STARTUP:
        async def warm_up_embeddings() -> None:
            try:
                from app.pipelines.rag_pipeline import get_embedding_service
                await asyncio.to_thread(get_embedding_service)
                logger.info("Embedding model loaded")
            except Exception as e:
                logger.warning("Embedding model load deferred", error=str(e))

        asyncio.create_task(warm_up_embeddings())

    logger.info("Application startup complete")
    yield

    # Shutdown
    logger.info("Shutting down...")
    try:
        from app.pipelines.file_processor import stop_document_workers
        await stop_document_workers()
    except Exception as e:
        logger.warning("Document worker shutdown skipped", error=str(e))
    try:
        from app.pipelines.rag_pipeline import close_openai_client
        await close_openai_client()
    except Exception as e:
        logger.warning("OpenAI client shutdown skipped", error=str(e))
    await close_db()
    await close_redis()
    logger.info("Shutdown complete")


# ─── Application Factory ───────────────────────────────────────

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="""
## AI-Powered Statistical Analytics Platform

Enterprise-grade bilingual (Arabic + English) analytics platform combining:
- 📊 PowerBI-style KPI dashboards
- 🤖 ChatGPT-style conversational analytics (RAG)
- 📈 AI-generated Apache ECharts visualizations
- 📁 PDF / Excel / CSV processing pipeline
- 🔮 Statistical forecasting and anomaly detection
- 🌐 Full Arabic RTL support

### Authentication
All endpoints (except `/auth/login` and `/auth/register`) require Bearer JWT authentication.
    """,
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

# ─── Middleware ────────────────────────────────────────────────

app.add_middleware(GZipMiddleware, minimum_size=1000)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count", "Content-Range"],
)

# ─── Global Exception Handlers ────────────────────────────────

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(
        "Unhandled exception",
        path=request.url.path,
        method=request.method,
        error=str(exc),
        exc_info=True,
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"success": False, "message": "Internal server error", "detail": str(exc)},
    )


# ─── Routes ───────────────────────────────────────────────────

app.include_router(api_router)


@app.get("/health", tags=["Health"])
async def health_check():
    """Health check endpoint for Docker and load balancer."""
    return {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
    }


@app.get("/", tags=["Root"])
async def root():
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs" if settings.DEBUG else "Disabled in production",
    }
