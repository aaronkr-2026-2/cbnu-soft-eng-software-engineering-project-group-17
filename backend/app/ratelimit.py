"""A small in-memory rate limiter for the write endpoints.

Why not a library: the whole job is "count requests per minute per address", which fits in
this file and can be explained line by line (AGENTS.md: no dependency to make one line shorter).

Each limit has two numbers (config.RATE_LIMITS): requests per minute from one client address,
and requests per minute from everyone together. The second one matters because the address
can be faked (see ADR 004): even then, the total load on the database stays bounded.

Limits live in memory, so they reset when the process restarts and are not shared between
processes. Render runs one process, so that is enough here.
"""
import threading
import time

from fastapi import HTTPException, Request

from . import config

WINDOW_SECONDS = 60
_counts: dict[tuple[str, str, int], int] = {}
_lock = threading.Lock()


def _window() -> int:
    return int(time.time() // WINDOW_SECONDS)


def hit(name: str, client: str) -> bool:
    """Count one request; return False if it goes over the per-client or the total limit."""
    per_client, total = config.RATE_LIMITS[name]
    window = _window()
    with _lock:
        for key in [k for k in _counts if k[2] < window]:  # forget finished windows
            del _counts[key]
        client_key, total_key = (name, client, window), (name, "*", window)
        if _counts.get(client_key, 0) >= per_client or _counts.get(total_key, 0) >= total:
            return False
        _counts[client_key] = _counts.get(client_key, 0) + 1
        _counts[total_key] = _counts.get(total_key, 0) + 1
        return True


def reset() -> None:
    """Forget all counts (used by tests)."""
    with _lock:
        _counts.clear()


def limit(name: str):
    """FastAPI dependency factory: `Depends(limit("seed"))` on an endpoint."""
    def check(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        if not hit(name, client):
            raise HTTPException(status_code=429, detail="Too many requests. Please wait a minute and try again.")
    return check
