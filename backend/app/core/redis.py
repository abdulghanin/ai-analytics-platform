"""
Async Redis client for caching, session management, and pub/sub.
Provides typed get/set operations with automatic serialization.
"""
import json
from typing import Any, Optional

import structlog
from redis.asyncio import Redis, from_url

from app.core.config import settings

logger = structlog.get_logger(__name__)

_redis_client: Optional[Redis] = None


async def get_redis() -> Redis:
    """Get or create the Redis connection pool."""
    global _redis_client
    if _redis_client is None:
        _redis_client = from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=50,
        )
    return _redis_client


async def close_redis() -> None:
    """Close Redis connection on shutdown."""
    global _redis_client
    if _redis_client:
        await _redis_client.aclose()
        _redis_client = None
        logger.info("Redis connection closed")


class CacheService:
    """High-level Redis cache operations with JSON serialization."""

    def __init__(self, redis: Redis, prefix: str = "analytics"):
        self.redis = redis
        self.prefix = prefix

    def _key(self, key: str) -> str:
        return f"{self.prefix}:{key}"

    async def get(self, key: str) -> Optional[Any]:
        """Get a cached value, returns None if missing or expired."""
        try:
            value = await self.redis.get(self._key(key))
            if value is None:
                return None
            return json.loads(value)
        except Exception as e:
            logger.warning("Cache get failed", key=key, error=str(e))
            return None

    async def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[int] = None,
    ) -> bool:
        """Set a cached value with optional TTL in seconds."""
        try:
            serialized = json.dumps(value, default=str)
            await self.redis.set(
                self._key(key),
                serialized,
                ex=ttl or settings.REDIS_CACHE_TTL,
            )
            return True
        except Exception as e:
            logger.warning("Cache set failed", key=key, error=str(e))
            return False

    async def delete(self, key: str) -> bool:
        """Delete a cached value."""
        try:
            await self.redis.delete(self._key(key))
            return True
        except Exception as e:
            logger.warning("Cache delete failed", key=key, error=str(e))
            return False

    async def invalidate_pattern(self, pattern: str) -> int:
        """Delete all keys matching a pattern without blocking Redis."""
        try:
            deleted = 0
            batch = []
            async for key in self.redis.scan_iter(match=self._key(pattern), count=500):
                batch.append(key)
                if len(batch) >= 500:
                    deleted += await self.redis.delete(*batch)
                    batch.clear()
            if batch:
                deleted += await self.redis.delete(*batch)
            return deleted
        except Exception as e:
            logger.warning("Cache pattern invalidate failed", pattern=pattern, error=str(e))
            return 0

    async def exists(self, key: str) -> bool:
        """Check if a cache key exists."""
        return bool(await self.redis.exists(self._key(key)))

    async def increment(self, key: str, amount: int = 1) -> int:
        """Atomic increment for rate limiting and counters."""
        return await self.redis.incrby(self._key(key), amount)

    async def expire(self, key: str, ttl: int) -> bool:
        """Reset TTL on an existing key."""
        return bool(await self.redis.expire(self._key(key), ttl))
