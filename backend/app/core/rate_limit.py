from collections import defaultdict, deque
import math
import time
from typing import Callable, Deque, Dict, Tuple

from fastapi import HTTPException, Request, status

# In-memory sliding-window buckets keyed by (bucket_name, client_ip)
_buckets: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def clear_rate_limits() -> None:
    """Clear all in-memory rate-limit counters (useful for tests)."""
    _buckets.clear()


def rate_limit(
    bucket: str,
    max_requests: int,
    window_seconds: int = 60,
) -> Callable[[Request], None]:
    """FastAPI dependency enforcing a sliding-window per-IP rate limit."""

    def _dependency(request: Request) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, _get_client_ip(request))
        q = _buckets[key]

        while q and q[0] <= cutoff:
            q.popleft()

        if len(q) >= max_requests:
            retry_after = max(1, math.ceil(window_seconds - (now - q[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Rate limit exceeded ({max_requests} requests per {window_seconds}s). "
                    f"Please retry in {retry_after}s."
                ),
                headers={"Retry-After": str(retry_after)},
            )

        q.append(now)

    return _dependency
