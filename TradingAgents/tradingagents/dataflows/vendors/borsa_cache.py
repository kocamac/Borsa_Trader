"""Disk cache for Borsa MCP answers.

Financial statements come from Is Yatirim through a slow scrape (100+ s) and the source throttles
repeated requests, so an answer is kept on disk and the next run reads it instead of asking again.
One JSON file per entry under ``<data_cache_dir>/borsa_mcp/`` (``BORSA_MCP_CACHE_DIR`` overrides).
In the container that is ``~/.tradingagents/cache/borsa_mcp``, which the compose file mounts at
``data\\cache\\borsa_mcp`` on the host.

A record is ``{"key", "fetched_at" (UTC ISO), "source", "newest_period", "content"}``. A *failure
marker* is the same shape under ``<key>.fail`` with ``kind`` and ``reason`` and no content: it
says "the source was asked and did not deliver", so the next runs do not ask again for a while.

The reader is forgiving (a missing, unreadable or malformed file is simply "no entry") and the
writer is atomic (temp file + rename), so a crash or a concurrent run never leaves half a file.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

DIR_ENV = "BORSA_MCP_CACHE_DIR"
REFRESH_ENV = "BORSA_MCP_REFRESH"

# Time to live per kind of data (brief: Faz 2 / 1).
STATEMENTS_TTL = timedelta(days=7)
STATEMENTS_SECONDARY_TTL = timedelta(hours=24)   # a statement set with a table from Mynet or Yahoo: Is Yatirim is retried tomorrow
RATIOS_TTL = timedelta(hours=24)       # ratios and company profile
NEWS_TTL = timedelta(minutes=30)       # KAP disclosures
NEWS_DETAIL_TTL = timedelta(days=30)   # one disclosure's body never changes (key: news_id)
INFLATION_TTL = timedelta(hours=24)
EVDS_TTL = timedelta(hours=6)
FAILURE_TTL = timedelta(minutes=30)    # how long "the source did not deliver" is remembered
STALE_OK = timedelta(days=45)          # an old statement record may stand in for a failed fetch up to this age


def now() -> datetime:
    """The current UTC time (one place to patch in tests)."""
    return datetime.now(timezone.utc)


def refresh_requested() -> bool:
    """``BORSA_MCP_REFRESH=1``: ignore time-to-live (and failure markers) and ask the source."""
    return (os.environ.get(REFRESH_ENV) or "").strip().lower() in ("1", "true", "yes", "on")


def cache_dir() -> Path:
    override = (os.environ.get(DIR_ENV) or "").strip()
    if override:
        return Path(override)
    from tradingagents.dataflows.config import get_config

    return Path(get_config()["data_cache_dir"]) / "borsa_mcp"


def _path(key: str) -> Path:
    return cache_dir() / (re.sub(r"[^A-Za-z0-9_.\-]", "_", key) + ".json")


def read(key: str) -> dict | None:
    """The record for ``key``, or None when there is none or the file is unusable."""
    path = _path(key)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logger.warning("Borsa MCP cache file %s is unreadable (%s); ignoring it.", path.name, exc)
        return None
    if not isinstance(record, dict) or age(record) is None:
        logger.warning("Borsa MCP cache file %s is malformed; ignoring it.", path.name)
        return None
    return record


def write(key: str, record: dict) -> None:
    """Store ``record`` for ``key`` (stamped now). A write that fails is logged, never raised."""
    record = dict(record, key=key, fetched_at=now().isoformat(timespec="seconds"))
    path = _path(key)
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=path.stem + ".", suffix=".tmp", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(record, fh, ensure_ascii=False)
        os.replace(tmp, path)
        tmp = None
    except (OSError, TypeError, ValueError) as exc:
        logger.warning("Could not write the Borsa MCP cache entry %s: %s", key, exc)
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def age(record: dict) -> timedelta | None:
    """How long ago the record was fetched; None when its timestamp is missing or unreadable."""
    try:
        fetched = datetime.fromisoformat(str(record["fetched_at"]))
    except (KeyError, ValueError):
        return None
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=timezone.utc)
    return now() - fetched


def fresh(record: dict | None, ttl: timedelta) -> bool:
    if record is None:
        return False
    a = age(record)
    return a is not None and timedelta(0) <= a < ttl


def fetched_on(record: dict) -> str:
    """The record's fetch date, ``YYYY-MM-DD`` (UTC)."""
    return str(record.get("fetched_at", ""))[:10]


def read_failure(key: str) -> dict | None:
    """The failure marker for ``key`` while it still counts (None once expired or when refreshing)."""
    if refresh_requested():
        return None
    marker = read(key + ".fail")
    return marker if fresh(marker, FAILURE_TTL) else None


def write_failure(key: str, kind: str, reason: str) -> None:
    write(key + ".fail", {"kind": kind, "reason": reason[:300]})
