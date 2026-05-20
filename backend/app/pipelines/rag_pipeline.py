"""
Enterprise RAG (Retrieval-Augmented Generation) Pipeline.

Architecture:
  1. Embed user query with BGE-M3
  2. Hybrid search in Qdrant (dense + sparse)
  3. Metadata filtering (document scope, language)
  4. Context assembly with citations
  5. Streaming response from OpenAI
  6. Conversational memory management
"""
import asyncio
import hashlib
import json
import threading
from typing import Any, AsyncGenerator, Optional
from uuid import UUID

import httpx
import structlog
from langchain.text_splitter import RecursiveCharacterTextSplitter
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    NamedSparseVector,
    NamedVector,
    ScoredPoint,
    SearchRequest,
)
from sentence_transformers import SentenceTransformer
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.core.redis import CacheService, get_redis
from app.schemas import Citation

logger = structlog.get_logger(__name__)

# ─── Singleton Instances ───────────────────────────────────────

_embedding_service: Optional["EmbeddingService"] = None
_qdrant_client: Optional["QdrantService"] = None
_openai_client: Optional[httpx.AsyncClient] = None
_embedding_service_lock = threading.Lock()


def get_openai_client() -> httpx.AsyncClient:
    global _openai_client
    if _openai_client is None:
        if not settings.OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY is not configured")
        _openai_client = httpx.AsyncClient(
            base_url=settings.OPENAI_BASE_URL.rstrip("/"),
            headers={
                "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                "Content-Type": "application/json",
            },
            timeout=settings.OPENAI_TIMEOUT,
        )
    return _openai_client


async def close_openai_client() -> None:
    global _openai_client
    if _openai_client is not None:
        await _openai_client.aclose()
        _openai_client = None


def get_embedding_service() -> "EmbeddingService":
    global _embedding_service
    if _embedding_service is None:
        with _embedding_service_lock:
            if _embedding_service is None:
                _embedding_service = EmbeddingService()
    return _embedding_service


async def get_qdrant_client() -> "QdrantService":
    global _qdrant_client
    if _qdrant_client is None:
        _qdrant_client = QdrantService()
        await _qdrant_client.initialize()
    return _qdrant_client


# ─── Embedding Service ─────────────────────────────────────────

class EmbeddingService:
    """
    BGE-M3 embedding service.
    Supports dense embeddings for semantic search.
    BGE-M3 is multilingual and works excellently for Arabic + English.
    """

    def __init__(self):
        logger.info("Loading embedding model", model=settings.EMBEDDING_MODEL)
        self.model = SentenceTransformer(
            settings.EMBEDDING_MODEL,
            device=settings.EMBEDDING_DEVICE,
        )
        self.dimension = 1024  # BGE-M3 output dimension
        # Limit concurrent embedding calls to avoid saturating threadpool/CPU
        import asyncio

        self._semaphore = asyncio.Semaphore(max(1, settings.EMBEDDING_CONCURRENCY))

    async def embed(self, text: str) -> list[float]:
        """Embed a single text string."""
        cache_key = f"embeddings:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"
        try:
            cache = CacheService(await get_redis(), prefix="rag")
            cached = await cache.get(cache_key)
            if cached:
                return cached
        except Exception as e:
            logger.debug("Embedding cache read skipped", error=str(e))

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self.model.encode(text, normalize_embeddings=True).tolist(),
        )
        try:
            cache = CacheService(await get_redis(), prefix="rag")
            await cache.set(cache_key, result, ttl=settings.QUERY_EMBEDDING_CACHE_TTL)
        except Exception as e:
            logger.debug("Embedding cache write skipped", error=str(e))
        return result

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed multiple texts in batches.

        Accepts optional progress by using an internal semaphore to limit
        parallel CPU usage. For streaming/partial upserts pass a
        progress callback when calling from the pipeline.
        """
        loop = asyncio.get_event_loop()
        all_embeddings: list[list[float]] = []

        for i in range(0, len(texts), settings.EMBEDDING_BATCH_SIZE):
            batch = texts[i : i + settings.EMBEDDING_BATCH_SIZE]
            async with self._semaphore:
                embeddings = await loop.run_in_executor(
                    None,
                    lambda b=batch: self.model.encode(
                        b, normalize_embeddings=True, batch_size=settings.EMBEDDING_BATCH_SIZE
                    ).tolist(),
                )
            all_embeddings.extend(embeddings)

        return all_embeddings

    async def embed_batch_with_callback(self, texts: list[str], callback=None) -> None:
        """Embed texts in batches and call `callback(start_index, embeddings)` after each batch.

        This variant streams batches to the provided callback and purposely does NOT
        accumulate all embeddings in memory to avoid large memory spikes when
        embedding big documents. Returns None.
        """
        loop = asyncio.get_event_loop()

        for i in range(0, len(texts), settings.EMBEDDING_BATCH_SIZE):
            batch = texts[i : i + settings.EMBEDDING_BATCH_SIZE]
            async with self._semaphore:
                embeddings = await loop.run_in_executor(
                    None,
                    lambda b=batch: self.model.encode(
                        b, normalize_embeddings=True, batch_size=settings.EMBEDDING_BATCH_SIZE
                    ).tolist(),
                )

            if callback:
                try:
                    await callback(i, embeddings)
                except Exception:
                    logger.debug("Embedding progress callback failed", start=i)

        return None


# ─── Qdrant Service ────────────────────────────────────────────

class QdrantService:
    """
    Qdrant vector store operations.
    Manages collection creation and hybrid search.
    """

    def __init__(self):
        self.client = AsyncQdrantClient(
            host=settings.QDRANT_HOST,
            port=settings.QDRANT_PORT,
            https=settings.QDRANT_HTTPS,
            api_key=settings.QDRANT_API_KEY,
            timeout=30,
        )
        self.collection = settings.QDRANT_COLLECTION

    async def initialize(self) -> None:
        """Ensure the Qdrant collection exists with correct config."""
        from qdrant_client.models import (
            Distance,
            VectorParams,
        )

        try:
            collections = await self.client.get_collections()
            existing = [c.name for c in collections.collections]

            if self.collection not in existing:
                await self.client.create_collection(
                    collection_name=self.collection,
                    vectors_config=VectorParams(
                        size=settings.QDRANT_VECTOR_SIZE,
                        distance=Distance.COSINE,
                    ),
                )
                logger.info("Qdrant collection created", collection=self.collection)
            else:
                logger.info("Qdrant collection exists", collection=self.collection)
        except Exception as e:
            logger.error("Qdrant initialization failed", error=str(e))
            raise

    async def upsert_points(self, document_id: str, points: list) -> None:
        """Batch upsert vector points for a document."""
        from qdrant_client.models import PointStruct
        batch_size = settings.QDRANT_UPSERT_BATCH_SIZE
        for i in range(0, len(points), batch_size):
            batch = points[i : i + batch_size]
            await self.client.upsert(
                collection_name=self.collection,
                points=batch,
                wait=settings.QDRANT_WAIT_FOR_UPSERT,
            )

    async def search(
        self,
        query_vector: list[float],
        top_k: int = settings.RAG_TOP_K,
        score_threshold: float = settings.RAG_SCORE_THRESHOLD,
        document_ids: Optional[list[str]] = None,
        owner_id: Optional[str] = None,
        language: Optional[str] = None,
    ) -> list[ScoredPoint]:
        """
        Semantic search with optional metadata filtering.
        Supports document scope, owner, and language filters.
        """
        conditions = []

        if document_ids:
            conditions.append(
                FieldCondition(key="document_id", match=MatchAny(any=document_ids))
            )
        if owner_id:
            conditions.append(
                FieldCondition(key="owner_id", match=MatchValue(value=owner_id))
            )
        if language:
            conditions.append(
                FieldCondition(key="language", match=MatchValue(value=language))
            )

        query_filter = Filter(must=conditions) if conditions else None

        results = await self.client.search(
            collection_name=self.collection,
            query_vector=query_vector,
            limit=top_k,
            score_threshold=score_threshold,
            query_filter=query_filter,
            with_payload=True,
        )
        return results

    async def delete_document_points(self, document_id: str) -> None:
        """Remove all vector points for a deleted document."""
        from qdrant_client.models import FieldCondition, Filter, MatchValue
        await self.client.delete(
            collection_name=self.collection,
            points_selector=Filter(
                must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))]
            ),
        )


# ─── RAG Pipeline ──────────────────────────────────────────────

SYSTEM_PROMPT_EN = """You are an expert AI analyst for a government/enterprise analytics platform.

Your role:
- Answer questions about data, reports, and documents with precision
- Provide statistical insights and identify trends
- Generate structured analysis and executive summaries
- Cite your sources clearly using [Doc: filename, Page: N] format
- When generating charts, output valid ECharts JSON configurations

Guidelines:
- Be concise but thorough
- Use professional, formal language appropriate for government/enterprise
- If data is insufficient, say so clearly
- Always ground answers in the provided context
- Do not invent values, rows, columns, totals, or file contents that are not present in the retrieved context
- For spreadsheets, use sheet names, column names, and row values exactly as provided
- If the user asks for exact full-table calculations and only partial rows are in context, say that exact analysis requires the tabular analytics endpoints
- Format numerical data clearly with units
- Detect the user's language and respond in kind (Arabic or English)

Context from retrieved documents:
{context}"""

SYSTEM_PROMPT_AR = """أنت محلل ذكاء اصطناعي خبير لمنصة تحليلات حكومية/مؤسسية.

دورك:
- الإجابة على الأسئلة المتعلقة بالبيانات والتقارير والوثائق بدقة
- تقديم رؤى إحصائية وتحديد الاتجاهات
- إنشاء تحليلات منظمة وملخصات تنفيذية
- الاستشهاد بمصادرك بوضوح باستخدام تنسيق [وثيقة: اسم الملف، صفحة: رقم]
- عند إنشاء المخططات، أخرج تكوينات ECharts JSON صالحة

إرشادات:
- كن موجزًا ولكن شاملًا
- استخدم لغة مهنية ورسمية مناسبة للحكومة/المؤسسة
- إذا كانت البيانات غير كافية، قل ذلك بوضوح
- اربط الإجابات دائمًا بالسياق المقدم
- نسق البيانات الرقمية بوضوح مع الوحدات

السياق من الوثائق المسترجعة:
{context}"""


class RAGPipeline:
    """
    Full RAG pipeline orchestrating retrieval → context assembly → streaming LLM response.
    """

    def __init__(self):
        self.embedding_service = get_embedding_service()
        self.openai = get_openai_client()

    async def stream_response(
        self,
        query: str,
        conversation_history: list[dict[str, str]],
        language: str = "en",
        document_ids: Optional[list[str]] = None,
        owner_id: Optional[str] = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """
        Main RAG streaming entry point.
        
        Yields dicts: 
          {"type": "token", "content": str}
          {"type": "citations", "citations": [...]}
          {"type": "done", "usage": {...}}
          {"type": "error", "message": str}
        """
        try:
            # 1. Embed query
            query_vector = await self.embedding_service.embed(query)

            # 2. Retrieve relevant chunks
            qdrant = await get_qdrant_client()
            search_results = await qdrant.search(
                query_vector=query_vector,
                top_k=settings.RAG_TOP_K,
                score_threshold=settings.RAG_SCORE_THRESHOLD,
                document_ids=document_ids,
                owner_id=owner_id,
            )

            # 3. Assemble context + citations
            context, citations = self._assemble_context(search_results, language)

            # 4. Build system prompt
            system_prompt_template = SYSTEM_PROMPT_AR if language == "ar" else SYSTEM_PROMPT_EN
            system_prompt = system_prompt_template.format(context=context)

            # 5. Build messages with conversational history
            messages = self._build_messages(conversation_history, query)

            # 6. Stream from OpenAI
            usage = {}
            payload = {
                "model": settings.OPENAI_MODEL,
                "messages": [{"role": "system", "content": system_prompt}, *messages],
                "max_tokens": settings.OPENAI_MAX_TOKENS,
                "temperature": 0.2,
                "stream": True,
                "stream_options": {"include_usage": True},
            }
            async with self.openai.stream("POST", "/chat/completions", json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line.removeprefix("data: ").strip()
                    if data == "[DONE]":
                        break

                    event = json.loads(data)
                    if event.get("usage"):
                        usage = {
                            "input_tokens": event["usage"].get("prompt_tokens"),
                            "output_tokens": event["usage"].get("completion_tokens"),
                        }
                        continue

                    for choice in event.get("choices", []):
                        text = choice.get("delta", {}).get("content")
                        if text:
                            yield {"type": "token", "content": text}

            # 7. Emit citations and completion
            yield {"type": "citations", "citations": [c.model_dump(mode="json") for c in citations]}
            yield {"type": "done", "usage": usage}

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                yield {"type": "error", "message": "Rate limit exceeded. Please try again shortly."}
                return
            logger.error("OpenAI API error", status=e.response.status_code, error=e.response.text)
            yield {"type": "error", "message": "An error occurred while processing your request."}
        except httpx.TimeoutException:
            yield {"type": "error", "message": "Request timed out. Please try again."}
        except ValueError as e:
            logger.error("OpenAI configuration error", error=str(e))
            yield {"type": "error", "message": "OpenAI API key is not configured."}
        except Exception as e:
            logger.error("RAG pipeline error", error=str(e))
            yield {"type": "error", "message": "An error occurred while processing your request."}

    def _assemble_context(
        self,
        results: list[ScoredPoint],
        language: str,
    ) -> tuple[str, list[Citation]]:
        """
        Build context string and citation list from Qdrant search results.
        Respects token budget for context window.
        """
        context_parts = []
        citations = []
        token_budget = settings.RAG_MAX_CONTEXT_TOKENS
        estimated_tokens = 0

        for idx, result in enumerate(results, start=1):
            payload = result.payload or {}
            content = payload.get("content", "")
            if not content:
                continue

            # Rough token estimate (4 chars ≈ 1 token)
            chunk_tokens = len(content) // 4
            if estimated_tokens + chunk_tokens > token_budget:
                break

            doc_name = payload.get("filename", "Unknown")
            page = payload.get("page_number")
            page_str = f", Page {page}" if page else ""
            sheet = payload.get("sheet_name") or (payload.get("metadata") or {}).get("sheet_name")
            sheet_str = f", Sheet: {sheet}" if sheet else ""

            context_parts.append(
                f"[Source {idx}: {doc_name}{page_str}{sheet_str}]\n{content}"
            )
            estimated_tokens += chunk_tokens

            citations.append(Citation(
                document_id=UUID(payload["document_id"]),
                document_name=doc_name,
                chunk_index=payload.get("chunk_index", idx),
                page_number=page,
                content_preview=content[:200],
                relevance_score=round(result.score, 3),
            ))

        context = "\n\n---\n\n".join(context_parts) if context_parts else (
            "No relevant documents found. Answer based on general knowledge or ask the user to upload relevant documents."
            if language == "en"
            else "لم يتم العثور على وثائق ذات صلة. يرجى تحميل الوثائق المناسبة."
        )

        return context, citations

    def _build_messages(
        self,
        history: list[dict[str, str]],
        current_query: str,
    ) -> list[dict[str, str]]:
        """
        Build OpenAI messages array with conversation history.
        Truncates history to prevent context overflow.
        """
        max_history = settings.RAG_MAX_HISTORY_MESSAGES
        truncated = history[-max_history:] if len(history) > max_history else history

        messages = list(truncated)
        messages.append({"role": "user", "content": current_query})
        return messages


# ─── Chart Generation ──────────────────────────────────────────

CHART_SYSTEM_PROMPT = """You are an expert data visualization engineer.
When asked to generate a chart, respond ONLY with a valid JSON object containing an Apache ECharts configuration.
The JSON must have this structure:
{
  "title": "Chart title in user's language",
  "title_ar": "Chart title in Arabic",
  "chart_type": "bar|line|pie|scatter|heatmap|gauge",
  "echarts_config": {
    "title": {"text": "..."},
    "tooltip": {...},
    "legend": {...},
    "xAxis": {...},
    "yAxis": {...},
    "series": [...]
  },
  "data_summary": "Brief summary of what the chart shows",
  "data_summary_ar": "ملخص موجز لما يظهره المخطط"
}

Use professional colors. Support RTL for Arabic labels.
Do NOT include any text outside the JSON object."""


class ChartGenerationService:
    """Generates Apache ECharts configurations from natural language + data."""

    def __init__(self):
        self.openai = get_openai_client()
        self.embedding_service = get_embedding_service()

    async def generate(
        self,
        query: str,
        document_id: Optional[str] = None,
        owner_id: Optional[str] = None,
        language: str = "en",
    ) -> dict[str, Any]:
        """Generate an ECharts configuration from a user query + relevant data."""
        # Retrieve relevant data context
        query_vector = await self.embedding_service.embed(query)
        qdrant = await get_qdrant_client()
        results = await qdrant.search(
            query_vector=query_vector,
            top_k=5,
            document_ids=[document_id] if document_id else None,
            owner_id=owner_id,
        )

        context_data = "\n".join([
            r.payload.get("content", "") for r in results if r.payload
        ])

        user_message = f"Data context:\n{context_data}\n\nUser request: {query}\nLanguage: {language}"

        response = await self.openai.post(
            "/chat/completions",
            json={
                "model": settings.OPENAI_MODEL,
                "max_tokens": min(settings.OPENAI_MAX_TOKENS, 1200),
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": CHART_SYSTEM_PROMPT},
                    {"role": "user", "content": user_message},
                ],
            },
        )
        response.raise_for_status()

        raw = response.json()["choices"][0]["message"]["content"].strip()
        # Strip any markdown code fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        return json.loads(raw)
