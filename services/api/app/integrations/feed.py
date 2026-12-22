"""Cached HTTP fetch with an honest status.

live:        fetched within the source's refresh interval
stale:       the source failed, the last good data is returned with its original time
unavailable: the source failed and there is nothing to show

Nothing here ever invents a value. Simulated content belongs in the caller, labelled "Simulated".
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

log = logging.getLogger("feed")
USER_AGENT = "3CityOS/0.1 (+https://github.com/ahmetkose44/3city-os)"
RETRY_S = 15          # after a failure, do not hit the source again sooner than this


@dataclass
class Feed:
    """One source: how to load it, how long a result stays fresh, how long an old one may still be shown."""
    name: str
    load: Callable[[httpx.Client], Any]
    ttl_s: float
    max_stale_s: float
    attribution: str
    _data: Any = None
    _ok_at: float | None = None
    _tried_at: float | None = None
    _error: str | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def get(self, client: httpx.Client | None = None, now: float | None = None) -> dict:
        with self._lock:          # concurrent requests share one upstream call
            now = time.time() if now is None else now
            fresh = self._ok_at is not None and now - self._ok_at < self.ttl_s
            cooling = self._error is not None and now - (self._tried_at or 0) < min(RETRY_S, self.ttl_s)
            if not fresh and not cooling:
                self._refresh(client, now)
            return self._result(now)

    def _refresh(self, client: httpx.Client | None, now: float) -> None:
        self._tried_at = now
        own = client is None
        c = client or httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT})
        try:
            self._data, self._ok_at, self._error = self.load(c), now, None
        except Exception as e:  # network, HTTP status or an unexpected format: report it, never raise to the page
            self._error = f"HTTP {e.response.status_code}" if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
            log.warning("%s failed: %s", self.name, self._error)
        finally:
            if own:
                c.close()

    def _result(self, now: float) -> dict:
        base = {"source": self.name, "attribution": self.attribution, "error": self._error}
        if self._ok_at is None or (self._error and now - self._ok_at > self.max_stale_s):
            return {**base, "status": "unavailable", "fetched_at": None, "data": None}
        return {**base, "status": "stale" if self._error else "live", "data": self._data,
                "fetched_at": datetime.fromtimestamp(self._ok_at, timezone.utc).isoformat()}


def get(client: httpx.Client, url: str, **params) -> httpx.Response:
    r = client.get(url, params=params or None)
    r.raise_for_status()
    return r
