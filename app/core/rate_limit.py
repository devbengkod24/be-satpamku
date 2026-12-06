import time
from collections import defaultdict

from fastapi import HTTPException, Request, status

from app.infra.redis_client import get_redis

_memory_buckets: dict[str, list[float]] = defaultdict(list)


class RateLimiter:
    def __init__(self, *, max_requests: int = 10, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    async def check(self, key: str) -> None:
        try:
            redis = get_redis()
            redis_key = f"rl:{key}"
            count = await redis.incr(redis_key)
            if count == 1:
                await redis.expire(redis_key, self.window_seconds)
            if count > self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Terlalu banyak percobaan. Silakan coba lagi nanti.",
                )
            return
        except HTTPException:
            raise
        except Exception:
            self._check_in_memory(key)

    def _check_in_memory(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        recent = [ts for ts in _memory_buckets[key] if ts > cutoff]
        if len(recent) >= self.max_requests:
            _memory_buckets[key] = recent
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Terlalu banyak percobaan. Silakan coba lagi nanti.",
            )
        recent.append(now)
        _memory_buckets[key] = recent


auth_rate_limiter = RateLimiter(max_requests=10, window_seconds=60)


async def limit_auth_requests(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    await auth_rate_limiter.check(f"auth:{client_ip}:{request.url.path}")
