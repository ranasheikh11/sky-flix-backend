import asyncio
import logging
import os
import time
from typing import Optional

import orjson
from redis.asyncio import ConnectionPool, Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class CacheManager:
    """Async cache and distributed lock manager backed by Redis with in-memory fallback."""

    def __init__(self, redis_url: str) -> None:
        self._redis_url = redis_url
        self._pool: Optional[ConnectionPool] = None
        self._redis: Optional[Redis] = None
        self._using_memory_fallback = False
        self._memory_store: dict[str, tuple[bytes, float]] = {}
        self._memory_locks: dict[str, float] = {}
        self._mem_mutex = asyncio.Lock()

    @property
    def is_redis_connected(self) -> bool:
        return self._redis is not None and not self._using_memory_fallback

    async def connect(self) -> None:
        """Initialize Redis connection pool; fall back to memory if Redis is unreachable."""
        if not self._redis_url or (
            os.environ.get("VERCEL") and "localhost" in self._redis_url
        ):
            self._using_memory_fallback = True
            self._redis = None
            logger.info("Using in-memory cache fallback (no external Redis configured).")
            return

        try:
            self._pool = ConnectionPool.from_url(
                self._redis_url,
                max_connections=50,
                decode_responses=False,
                socket_connect_timeout=2,
            )
            client = Redis(connection_pool=self._pool)
            await client.ping()
            self._redis = client
            self._using_memory_fallback = False
            logger.info("Connected to Redis at %s", self._redis_url)
        except Exception as exc:
            self._using_memory_fallback = True
            self._redis = None
            logger.warning("Redis unavailable (%s). Using in-memory cache fallback.", exc)

    async def close(self) -> None:
        """Cleanly close Redis connections."""
        if self._redis is not None:
            await self._redis.aclose()
        if self._pool is not None:
            await self._pool.disconnect()

    async def get_json(self, key: str) -> Optional[dict]:
        """Fetch and deserialize JSON object from cache."""
        if self._redis is not None:
            try:
                raw = await self._redis.get(key)
                return orjson.loads(raw) if raw else None
            except RedisError as exc:
                logger.warning("Redis get_json failed for %s: %s", key, exc)

        async with self._mem_mutex:
            entry = self._memory_store.get(key)
            if not entry:
                return None
            payload, expires_at = entry
            if time.monotonic() > expires_at:
                del self._memory_store[key]
                return None
            return orjson.loads(payload)

    async def set_json(self, key: str, value: dict, ttl_seconds: int) -> None:
        """Serialize and store JSON object with TTL."""
        encoded = orjson.dumps(value)
        if self._redis is not None:
            try:
                await self._redis.setex(key, ttl_seconds, encoded)
                return
            except RedisError as exc:
                logger.warning("Redis set_json failed for %s: %s", key, exc)

        async with self._mem_mutex:
            self._memory_store[key] = (encoded, time.monotonic() + ttl_seconds)

    async def acquire_lock(self, lock_key: str, ttl_seconds: int = 20) -> bool:
        """Acquire a short-lived distributed lock to deduplicate concurrent extractions."""
        if self._redis is not None:
            try:
                acquired = await self._redis.set(lock_key, b"1", nx=True, ex=ttl_seconds)
                return bool(acquired)
            except RedisError as exc:
                logger.warning("Redis acquire_lock failed for %s: %s", lock_key, exc)

        async with self._mem_mutex:
            now = time.monotonic()
            expires = self._memory_locks.get(lock_key)
            if expires is not None and now < expires:
                return False
            self._memory_locks[lock_key] = now + ttl_seconds
            return True

    async def release_lock(self, lock_key: str) -> None:
        """Release a distributed lock."""
        if self._redis is not None:
            try:
                await self._redis.delete(lock_key)
                return
            except RedisError as exc:
                logger.warning("Redis release_lock failed for %s: %s", lock_key, exc)

        async with self._mem_mutex:
            self._memory_locks.pop(lock_key, None)

    async def increment_rate_limit(self, key: str, window_seconds: int) -> int:
        """Increment request counter for a sliding/fixed window key and return current count."""
        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                pipe.incr(key)
                pipe.expire(key, window_seconds, nx=True)
                count, _ = await pipe.execute()
                return int(count)
            except RedisError as exc:
                logger.warning("Redis rate limit failed for %s: %s", key, exc)

        async with self._mem_mutex:
            now = time.monotonic()
            entry = self._memory_store.get(key)
            if entry is None or now > entry[1]:
                self._memory_store[key] = (b"1", now + window_seconds)
                return 1
            count = int(entry[0]) + 1
            self._memory_store[key] = (str(count).encode(), entry[1])
            return count
