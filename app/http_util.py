"""Shared HTTP helpers — module-level client reuse + simple TTL cache."""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx

DEFAULT_TIMEOUT = 15.0

_lock = threading.Lock()
_client: httpx.Client | None = None
_cache: dict[str, tuple[float, Any]] = {}


def get_client(timeout: float = DEFAULT_TIMEOUT) -> httpx.Client:
    """Process-wide client (connection pooling). Safe for single-user desktop."""
    global _client
    with _lock:
        if _client is None or _client.is_closed:
            _client = httpx.Client(
                timeout=timeout,
                headers={"User-Agent": "OrionCryptoDesk/1.5"},
                follow_redirects=True,
            )
        return _client


def get_json(
    url: str,
    *,
    params: dict | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    cache_ttl: float = 0,
) -> Any:
    key = f"GET:{url}:{params}"
    if cache_ttl > 0:
        hit = _cache.get(key)
        if hit and time.time() < hit[0]:
            return hit[1]
    client = get_client(timeout)
    r = client.get(url, params=params, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    if cache_ttl > 0:
        _cache[key] = (time.time() + cache_ttl, data)
    return data


def post_json(url: str, payload: dict, *, timeout: float = DEFAULT_TIMEOUT) -> Any:
    client = get_client(timeout)
    r = client.post(url, json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()


def clear_cache() -> None:
    _cache.clear()
