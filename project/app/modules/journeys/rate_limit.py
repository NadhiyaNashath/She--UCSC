"""Owner A: per-IP limits for the journey endpoints that need no account.

Held in this process only: each backend worker counts on its own and a restart
forgets. The address is the connection's own; forwarded headers are not read.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request

from app.modules.journeys.config import get_journey_settings

WINDOW_SECONDS = 60.0
# Bounds the memory a stream of new addresses can take.
MAX_ADDRESSES = 10_000

_lock = threading.Lock()
_hits: dict[tuple[str, str], deque[float]] = {}
clock: Callable[[], float] = time.monotonic


def reset() -> None:
    """Forget every count (tests)."""
    with _lock:
        _hits.clear()


def limit(name: str, setting: str) -> Callable[[Request], None]:
    """A dependency allowing ``setting`` requests a minute from one address."""

    def check(request: Request) -> None:
        allowed = getattr(get_journey_settings(), setting)
        key = (name, request.client.host if request.client else "unknown")
        now = clock()
        with _lock:
            if key not in _hits and len(_hits) >= MAX_ADDRESSES:
                del _hits[next(iter(_hits))]  # oldest first
            hits = _hits.setdefault(key, deque())
            while hits and now - hits[0] >= WINDOW_SECONDS:
                hits.popleft()
            if len(hits) >= allowed:
                wait = max(1, math.ceil(WINDOW_SECONDS - (now - hits[0])))
                raise HTTPException(429, "Too many requests", headers={"Retry-After": str(wait)})
            hits.append(now)

    return check
