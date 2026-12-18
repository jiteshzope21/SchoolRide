import json
import time
from collections import defaultdict
from typing import Any, Dict, Optional
import redis.asyncio as aioredis
from app.core.config import get_settings
from app.core.logging import logger


class CacheService:
    """Redis/Valkey cache service with graceful fallback when Redis is unavailable."""

    def __init__(self) -> None:
        self.client: Optional[aioredis.Redis] = None
        self.available: bool = False
        # In-memory fallback for rate-limiting only when Redis is down
        self._memory_rate_limits: Dict[str, list[float]] = defaultdict(list)

    async def connect(self) -> None:
        settings = get_settings()
        if not settings.REDIS_ENABLED:
            logger.info("Redis is disabled via REDIS_ENABLED=false. Running in degraded cache mode.")
            self.available = False
            return
        try:
            self.client = aioredis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            await self.client.ping()
            self.available = True
            logger.info("Connected to Redis/Valkey successfully.")
        except Exception as exc:
            logger.warning("Redis/Valkey unavailable (%s). Continuing with graceful fallback.", exc)
            self.client = None
            self.available = False

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None
            self.available = False

    async def health(self) -> Dict[str, Any]:
        settings = get_settings()
        if not settings.REDIS_ENABLED:
            return {"enabled": False, "status": "disabled"}
        if not self.client:
            return {"enabled": True, "status": "unavailable"}
        try:
            await self.client.ping()
            return {"enabled": True, "status": "connected"}
        except Exception as exc:
            self.available = False
            return {"enabled": True, "status": "error", "detail": str(exc)}

    async def get_json(self, key: str) -> Optional[Any]:
        if not self.available or not self.client:
            return None
        try:
            raw = await self.client.get(key)
            return json.loads(raw) if raw else None
        except Exception as exc:
            logger.debug("Redis get_json failed for %s: %s", key, exc)
            return None

    async def set_json(self, key: str, value: Any, ttl_seconds: int = 60) -> None:
        if not self.available or not self.client:
            return
        try:
            await self.client.setex(key, ttl_seconds, json.dumps(value, default=str))
        except Exception as exc:
            logger.debug("Redis set_json failed for %s: %s", key, exc)

    async def delete(self, *keys: str) -> None:
        if not self.available or not self.client or not keys:
            return
        try:
            await self.client.delete(*keys)
        except Exception as exc:
            logger.debug("Redis delete failed for %s: %s", keys, exc)

    async def check_rate_limit(self, key: str, max_attempts: int, window_seconds: int) -> bool:
        """Returns True if allowed, False if rate limit exceeded."""
        if self.available and self.client:
            try:
                current = await self.client.incr(key)
                if current == 1:
                    await self.client.expire(key, window_seconds)
                return current <= max_attempts
            except Exception as exc:
                logger.debug("Redis rate limit check failed, using memory fallback: %s", exc)

        now = time.time()
        window_start = now - window_seconds
        attempts = [t for t in self._memory_rate_limits[key] if t > window_start]
        attempts.append(now)
        self._memory_rate_limits[key] = attempts
        return len(attempts) <= max_attempts


cache_service = CacheService()
