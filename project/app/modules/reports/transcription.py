"""Stateless, per-instance transcription admission; never stores audio/text."""

import asyncio
from collections import deque
from time import monotonic


class TranscriptionAdmission:
    def __init__(self): self._history, self._active, self._lock = {}, set(), asyncio.Lock()
    async def acquire(self, owner: str, limit: int, window: int) -> bool:
        now = monotonic()
        async with self._lock:
            values = self._history.setdefault(owner, deque())
            while values and values[0] <= now - window: values.popleft()
            if owner in self._active or len(values) >= limit: return False
            values.append(now); self._active.add(owner); return True
    async def release(self, owner: str) -> None:
        async with self._lock: self._active.discard(owner)


admission = TranscriptionAdmission()
