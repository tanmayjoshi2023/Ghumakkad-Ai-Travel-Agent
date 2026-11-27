from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Generic, Literal, TypeVar

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.models.base import utc_now
from backend.models.searches import SearchResultCache

logger = logging.getLogger(__name__)
T = TypeVar("T")
CacheOutcome = Literal["hit", "coalesced", "miss"]

DEFAULT_L2_READ_TIMEOUT_SECONDS = 1.6


def build_canonical_cache_key(namespace: str, payload: Mapping[str, Any]) -> str:
    """Create a collision-resistant SHA-256 cache key from canonical parameters without PII."""
    encoded = json.dumps(
        {"ns": namespace, "params": payload},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return f"{namespace}:{digest}"


@dataclass
class _CacheEntry(Generic[T]):
    value: T
    expires_at: float


@dataclass
class _InFlightCall(Generic[T]):
    event: threading.Event
    value: T | None = None
    error: BaseException | None = None


class SingleFlightCache:
    """Thread-safe L1 LRU+TTL cache with bounded L2 PostgreSQL sharing and single-flight coalescing."""

    def __init__(
        self,
        *,
        max_entries: int = 512,
        session_factory: sessionmaker[Session] | None = None,
        l2_read_timeout_seconds: float = DEFAULT_L2_READ_TIMEOUT_SECONDS,
        async_l2_writes: bool | None = None,
    ) -> None:
        self._max_entries = max_entries
        self._session_factory = session_factory
        self._l2_read_timeout_seconds = l2_read_timeout_seconds
        self._is_sqlite = self._detect_sqlite(session_factory)
        # On remote PostgreSQL, persist L2 rows asynchronously so misses don't block the user
        # on WAN commit RTT; on local SQLite (tests), keep writes synchronous & deterministic.
        self._async_l2_writes = (not self._is_sqlite) if async_l2_writes is None else async_l2_writes
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, _CacheEntry[Any]] = OrderedDict()
        self._inflight: dict[str, _InFlightCall[Any]] = {}
        self._l2_executor = ThreadPoolExecutor(
            max_workers=4, thread_name_prefix="l2-cache-io"
        )

    @staticmethod
    def _detect_sqlite(session_factory: sessionmaker[Session] | None) -> bool:
        if session_factory is None:
            return True
        bind = session_factory.kw.get("bind")
        dialect = getattr(getattr(bind, "dialect", None), "name", None)
        return dialect == "sqlite"

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return entry.value

    def set(self, key: str, value: Any, *, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        expires_at = time.monotonic() + ttl_seconds
        with self._lock:
            self._prune_expired_unlocked(time.monotonic())
            self._entries[key] = _CacheEntry(value=value, expires_at=expires_at)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def get_or_compute(
        self,
        key: str,
        *,
        ttl_seconds: int,
        compute: Callable[[], T],
        cache_if: Callable[[T], bool] | None = None,
        force_refresh: bool = False,
        encode: Callable[[T], dict[str, Any]] | None = None,
        decode: Callable[[dict[str, Any]], T] | None = None,
        use_l2_read: bool = True,
    ) -> tuple[T, CacheOutcome]:
        """Return cached value (L1 then bounded L2 DB) or coalesce concurrent identical lookups."""
        inflight_key = f"{key}:refresh" if force_refresh else key
        now = time.monotonic()
        inflight_to_wait: _InFlightCall[T] | None = None
        is_leader = False

        with self._lock:
            if not force_refresh:
                entry = self._entries.get(key)
                if entry is not None:
                    if entry.expires_at > now:
                        self._entries.move_to_end(key)
                        return entry.value, "hit"
                    self._entries.pop(key, None)

            existing = self._inflight.get(inflight_key)
            if existing is not None:
                inflight_to_wait = existing
            else:
                inflight_to_wait = _InFlightCall(event=threading.Event())
                self._inflight[inflight_key] = inflight_to_wait
                is_leader = True

        if not is_leader and inflight_to_wait is not None:
            inflight_to_wait.event.wait()
            if inflight_to_wait.error is not None:
                raise inflight_to_wait.error
            if inflight_to_wait.value is not None:
                return inflight_to_wait.value, "coalesced"
            return compute(), "miss"

        assert inflight_to_wait is not None
        try:
            if (
                use_l2_read
                and not force_refresh
                and self._session_factory is not None
                and decode is not None
                and ttl_seconds > 0
            ):
                db_hit = self._load_shared_entry_bounded(key, decode=decode)
                if db_hit is not None:
                    value, remaining_ttl = db_hit
                    inflight_to_wait.value = value
                    self.set(key, value, ttl_seconds=max(1, int(remaining_ttl)))
                    return value, "hit"

            result = compute()
        except BaseException as error:
            inflight_to_wait.error = error
            raise
        else:
            inflight_to_wait.value = result
            should_cache = cache_if(result) if cache_if is not None else True
            # Only overwrite existing L1/L2 cache entries if upstream computation succeeded;
            # failed refreshes never destroy previously valid cached data.
            if should_cache and ttl_seconds > 0:
                self.set(key, result, ttl_seconds=ttl_seconds)
                if self._session_factory is not None and encode is not None:
                    encoded_payload = encode(result)
                    if self._async_l2_writes:
                        self._l2_executor.submit(
                            self._save_shared_entry, key, encoded_payload, ttl_seconds=ttl_seconds
                        )
                    else:
                        self._save_shared_entry(key, encoded_payload, ttl_seconds=ttl_seconds)
            return result, "miss"
        finally:
            with self._lock:
                if self._inflight.get(inflight_key) is inflight_to_wait:
                    self._inflight.pop(inflight_key, None)
            inflight_to_wait.event.set()

    def _load_shared_entry_bounded(
        self,
        key: str,
        *,
        decode: Callable[[dict[str, Any]], T],
    ) -> tuple[T, float] | None:
        if self._is_sqlite or self._l2_read_timeout_seconds <= 0:
            return self._load_shared_entry(key, decode=decode)
        future = self._l2_executor.submit(self._load_shared_entry, key, decode=decode)
        try:
            return future.result(timeout=self._l2_read_timeout_seconds)
        except FuturesTimeoutError:
            logger.debug(
                "Skipping slow L2 cache read after %.2fs timeout (key=%s).",
                self._l2_read_timeout_seconds,
                key.split(":", 1)[0],
            )
            return None
        except Exception:
            return None

    def _load_shared_entry(
        self,
        key: str,
        *,
        decode: Callable[[dict[str, Any]], T],
    ) -> tuple[T, float] | None:
        if self._session_factory is None:
            return None
        now = utc_now()
        try:
            with self._session_factory() as db:
                row = (
                    db.query(SearchResultCache)
                    .filter(
                        SearchResultCache.cache_key == key,
                        SearchResultCache.expires_at > now,
                    )
                    .one_or_none()
                )
                if row is None or not isinstance(row.payload, dict):
                    return None
                remaining = max(1.0, (row.expires_at - now).total_seconds())
                return decode(row.payload), remaining
        except (SQLAlchemyError, ValueError, TypeError):
            logger.debug("Ignoring shared L2 cache read failure.", exc_info=True)
            return None

    def _save_shared_entry(
        self,
        key: str,
        payload: dict[str, Any],
        *,
        ttl_seconds: int,
    ) -> None:
        if self._session_factory is None:
            return
        namespace = key.split(":", 1)[0][:32]
        now = utc_now()
        expires_at = now + timedelta(seconds=ttl_seconds)
        try:
            with self._session_factory() as db:
                row = db.get(SearchResultCache, key)
                if row is None:
                    db.add(
                        SearchResultCache(
                            cache_key=key,
                            namespace=namespace,
                            payload=payload,
                            observed_at=now,
                            expires_at=expires_at,
                        )
                    )
                else:
                    row.payload = payload
                    row.observed_at = now
                    row.expires_at = expires_at
                db.commit()
        except SQLAlchemyError:
            logger.debug("Ignoring shared L2 cache write failure.", exc_info=True)

    def _prune_expired_unlocked(self, now: float) -> None:
        expired = [key for key, item in self._entries.items() if item.expires_at <= now]
        for key in expired:
            self._entries.pop(key, None)
