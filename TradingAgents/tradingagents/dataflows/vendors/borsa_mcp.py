"""Borsa MCP vendor: BIST (``.IS``) fundamentals, statements, KAP news and prices.

Talks to a Borsa MCP server (``saidsurucu/borsa-mcp``) over MCP Streamable HTTP,
at the URL in ``BORSA_MCP_URL``. Only BIST symbols are served; anything else
raises ``NoMarketDataError`` so the router moves on to SEC EDGAR / Yahoo.

The server answers in a compact text format, not JSON: ``key: value`` lines,
``## section`` headings and fenced ``tsv`` tables (see docs/borsa-mcp/ornek-yanitlar).
``parse_response`` reads it; the vendor functions turn it into the header line plus
CSV text the Yahoo vendor also produces.

The agents run in parallel threads, so the async MCP client lives on one private
background event loop and the public functions stay plain synchronous calls.
"""

from __future__ import annotations

import asyncio
import contextlib
import csv
import hashlib
import io
import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, NamedTuple

from tradingagents.dataflows.date_window import (
    coverage_gap,
    in_window,
    withhold_live_profile,
    withhold_undated_statements,
)
from tradingagents.dataflows import coverage
from tradingagents.dataflows.vendors import borsa_cache, borsa_summary
from tradingagents.dataflows.vendors.yahoo import news as yahoo_news
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)

logger = logging.getLogger(__name__)

URL_ENV = "BORSA_MCP_URL"
DISABLED_ENV = "BORSA_MCP_DISABLED"   # =1: never touch the network, every call is "not configured"
TIMEOUT_SECONDS = 30.0
# "valuation" is Is Yatirim's own ratio scrape (F/K, PD/DD, FD/FAVOK): 88 s cold, measured. "comprehensive" adds
# the Buffett/health/advanced sets on top and took 155 s cold, which does not fit the 90 s allowance
# (docs/borsa-mcp/RAPOR_FAZ2_5.md); Owner Earnings, which came only from it, is therefore not in the overview.
RATIO_SET = "valuation"
PROFILE_TIMEOUT_SECONDS = 90.0   # per call; cold profile 22-37 s, cold valuation ratios 88 s (docs/borsa-mcp/RAPOR_FAZ2_5.md)
RATIOS_TIMEOUT_SECONDS = 120.0   # the ratio call alone: cold valuation set took 88 s against a 90 s cap, so it gets more room
SOURCE = "Borsa MCP"
CURRENCY = "TRY"
# Statements are scraped on demand (Is Yatirim answers in ~100-150 s, or not at all when it throttles us),
# so they get a longer allowance; one call serves all three statements. 240 s: the server's own chain budget is
# 200 s (statement_chain.py), so it always answers, from a fallback if need be, before the client gives up.
STATEMENT_TIMEOUT_SECONDS = 240.0
STATEMENT_CACHE_SECONDS = 600.0
NEWS_FETCH_LIMIT = 30
NEWS_RETRY_DELAY = 2.0

# Mynet prints KAP times in Turkey local time (no offset in the text); Turkey has no DST.
_TURKEY = timezone(timedelta(hours=3))
# Mynet writes the month in English ("Dec") or Turkish ("Ara"), depending on the day's response:
# the first three letters of either name.
_MONTHS = {
    "jan": 1, "oca": 1, "feb": 2, "şub": 2, "sub": 2, "mar": 3, "apr": 4, "nis": 4, "may": 5,
    "jun": 6, "haz": 6, "jul": 7, "tem": 7, "aug": 8, "ağu": 8, "agu": 8, "sep": 9, "eyl": 9,
    "oct": 10, "eki": 10, "nov": 11, "kas": 11, "dec": 12, "ara": 12,
}

_BIST_CODE = re.compile(r"^[A-Z0-9]{2,8}$")
_NOT_FOUND_HINTS = ("invalid symbol", "not found", "could not be found", "no data", "bulunamad")


# ---------------------------------------------------------------- transport

class ToolResult(NamedTuple):
    text: str
    is_error: bool


_loop: asyncio.AbstractEventLoop | None = None
_loop_lock = threading.Lock()
_server_lock = threading.Lock()   # one call at a time for the tools that scrape Is Yatirim (see call_tools)
# These tools reach Is Yatirim, which throttles parallel requests; the others (news, prices, quotes)
# go to other sources and need not wait for them.
_SERIAL_TOOLS = frozenset({"get_financial_statements", "get_financial_ratios"})


def _get_loop() -> asyncio.AbstractEventLoop:
    """The single background loop every MCP call runs on, started on first use."""
    global _loop
    with _loop_lock:
        if _loop is None or not _loop.is_running():
            loop = asyncio.new_event_loop()
            threading.Thread(target=loop.run_forever, name="borsa-mcp-loop", daemon=True).start()
            _loop = loop
        return _loop


def _ensure_enabled() -> None:
    if (os.environ.get(DISABLED_ENV) or "").strip().lower() in ("1", "true", "yes", "on"):
        raise VendorNotConfiguredError(f"{DISABLED_ENV} is set; Borsa MCP is switched off for this run")


def _base_url() -> str:
    _ensure_enabled()
    url = (os.environ.get(URL_ENV) or "").strip()
    if not url:
        raise VendorNotConfiguredError(f"{URL_ENV} is not set; Borsa MCP is not configured")
    return url


async def _session_calls(url: str, calls: list[tuple[str, dict]]) -> list[ToolResult]:
    """One MCP session, the calls made one after another."""
    from mcp import ClientSession

    try:  # the client's name differs between mcp releases
        from mcp.client.streamable_http import streamablehttp_client as _client
    except ImportError:  # pragma: no cover - newer mcp
        from mcp.client.streamable_http import streamable_http_client as _client

    results: list[ToolResult] = []
    async with _client(url) as streams:
        read, write = streams[0], streams[1]
        async with ClientSession(read, write) as session:
            await session.initialize()
            for name, arguments in calls:
                # No per-call timeout argument: its type differs between mcp 1.x (timedelta) and
                # 2.x (float); call_tools bounds the whole session with asyncio.wait_for instead.
                res = await session.call_tool(name, arguments)
                text = "\n".join(getattr(c, "text", "") or "" for c in (res.content or []))
                flag = getattr(res, "isError", None)
                if flag is None:    # mcp 2.x spells it is_error
                    flag = getattr(res, "is_error", False)
                results.append(ToolResult(text, bool(flag)))
    return results


def call_tools(calls: list[tuple[str, dict]], timeout: float | None = None) -> list[ToolResult]:
    """Run ``calls`` ([(tool, arguments)]) in one session and return their results.

    Raises VendorNotConfiguredError without a URL (or without the ``mcp`` package) and
    VendorUnavailableError on a connection failure, timeout or server error. ``timeout`` is the
    allowance per call in seconds (default TIMEOUT_SECONDS).
    """
    url = _base_url()
    per_call = TIMEOUT_SECONDS if timeout is None else timeout
    try:
        import mcp  # noqa: F401
    except ImportError as exc:
        raise VendorNotConfiguredError("the 'mcp' package is not installed") from exc

    async def _bounded():
        return await asyncio.wait_for(_session_calls(url, calls), timeout=per_call * max(1, len(calls)) + 5)

    # Is Yatirim throttles parallel requests, so the tools that scrape it go one at a time (each gets
    # its own allowance, counted from when it starts). The server itself no longer blocks while it
    # scrapes (local-nonblocking.patch), so news, prices and quotes are not made to wait for them.
    serial = any(name in _SERIAL_TOOLS for name, _ in calls)
    with (_server_lock if serial else contextlib.nullcontext()):
        future = asyncio.run_coroutine_threadsafe(_bounded(), _get_loop())
        try:
            return future.result(timeout=per_call * max(1, len(calls)) + 10)
        except TimeoutError as exc:  # asyncio and concurrent.futures timeouts are TimeoutError on 3.11+
            future.cancel()
            raise VendorUnavailableError(f"Borsa MCP timed out after {per_call:.0f}s per call") from exc
        except VendorUnavailableError:
            raise
        except Exception as exc:  # connection refused, HTTP 5xx, protocol errors, ExceptionGroup
            leaf = _leaf(exc)
            if "timeout" in type(leaf).__name__.lower():
                raise VendorUnavailableError(f"Borsa MCP timed out ({type(leaf).__name__}) after {per_call:.0f}s per call") from exc
            raise VendorUnavailableError(f"Borsa MCP unreachable or failed: {type(leaf).__name__}: {_short(leaf)}") from exc


def _leaf(exc: BaseException) -> BaseException:
    """The innermost real error of an ExceptionGroup (anyio task groups wrap everything in one)."""
    while getattr(exc, "exceptions", None):
        exc = exc.exceptions[0]
    return exc


def _short(exc: BaseException) -> str:
    text = str(exc) or repr(exc)
    return text if len(text) <= 200 else text[:200] + "..."


# ------------------------------------------------------- cached raw calls

def _entry_name(tool: str, args: dict) -> str:
    digest = hashlib.sha1(json.dumps(args, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:10]
    return f"{tool}_{args.get('symbol') or args.get('query') or ''}_{digest}"


def _call_cached(specs: list[tuple[str, dict, "timedelta | None"]], timeout: float | None = None) -> list[tuple[ToolResult, str | None]]:
    """Like ``call_tools``, but a spec with a time-to-live is answered from disk while its entry is fresh.

    Returns (result, cache date) per spec: the date is None for an answer fetched now. The calls that
    still have to go out share one session. Only clean answers are stored (no error flag, no
    ``error:`` line); ``BORSA_MCP_REFRESH=1`` skips the reading.
    """
    _ensure_enabled()
    refresh = borsa_cache.refresh_requested()
    slots: list[tuple[ToolResult, str | None] | None] = [None] * len(specs)
    todo: list[int] = []
    for i, (tool, args, ttl) in enumerate(specs):
        record = None if (ttl is None or refresh) else borsa_cache.read(_entry_name(tool, args))
        if record and borsa_cache.fresh(record, ttl) and isinstance(record.get("content"), str):
            slots[i] = (ToolResult(record["content"], False), borsa_cache.fetched_on(record))
        else:
            todo.append(i)
    if todo:
        live = call_tools([(specs[i][0], specs[i][1]) for i in todo], timeout=timeout)
        for i, res in zip(todo, live):
            slots[i] = (res, None)
            tool, args, ttl = specs[i]
            if ttl is not None and not res.is_error and parse_response(res.text).error is None:
                borsa_cache.write(_entry_name(tool, args), {"content": res.text})
    return slots  # type: ignore[return-value]


def _oldest(dates) -> str | None:
    found = [d for d in dates if d]
    return min(found) if found else None


class Attempt(NamedTuple):
    """One independent raw call: its answer (None when it failed), the cache date and why it failed."""
    result: "ToolResult | None"
    cached_on: str | None
    failure: str | None


_flight_locks: dict[str, threading.Lock] = {}
_flight_guard = threading.Lock()


def _attempt(tool: str, args: dict, ttl: "timedelta | None", timeout: float | None = None) -> Attempt:
    """One call that may fail without taking its neighbours down: never raises for an outage.

    Same-process callers asking for the same entry at the same time share one fetch (the second one
    finds the first one's answer on disk). The source is asked ONCE: a failure (timeout, server error,
    ``error:`` answer) is remembered as a failure marker for ``FAILURE_TTL`` and the next callers
    skip the call instead of asking again. ``BORSA_MCP_REFRESH=1`` ignores the marker.
    """
    _ensure_enabled()
    name = _entry_name(tool, args)
    with _flight_guard:
        lock = _flight_locks.setdefault(name, threading.Lock())
    with lock:
        if ttl is not None:
            record = None if borsa_cache.refresh_requested() else borsa_cache.read(name)
            if not (record and borsa_cache.fresh(record, ttl) and isinstance(record.get("content"), str)):
                marker = borsa_cache.read_failure(name)
                if marker:
                    return Attempt(None, None, f"yakın zamanda başarısız oldu, yeniden denenmedi ({marker.get('reason', '')})"[:200])
        try:
            ((res, on),) = _call_cached([(tool, args, ttl)], timeout=timeout)
        except VendorNotConfiguredError:
            raise
        except (VendorUnavailableError, NoMarketDataError) as exc:
            if ttl is not None:
                borsa_cache.write_failure(name, "unavailable", str(exc))
            return Attempt(None, None, _short(exc))
    problem = res.text if res.is_error else parse_response(res.text).error
    if problem:
        if ttl is not None and on is None:
            borsa_cache.write_failure(name, "nodata" if any(h in problem.lower() for h in _NOT_FOUND_HINTS) else "unavailable", problem)
        return Attempt(None, on, _short(problem))
    return Attempt(res, on, None)


# ------------------------------------------------------------------ parsing

class Parsed(NamedTuple):
    kv: dict
    tables: list
    error: str | None
    sections: dict   # heading -> its own key/value pairs (a one-row list arrives as a record, not a table)
    table_types: list   # each table's preceding ``statement_type:`` value (None when it had none)
    table_sources: tuple = ()   # each table's own ``source:`` line after its ``statement_type:`` (None when it had none)


_KV = re.compile(r"^([A-Za-z][A-Za-z0-9_]*): ?(.*)$")
_HEADING = re.compile(r"^#{1,6} +(.+?) *$")


def parse_response(text: str) -> Parsed:
    """Split a Borsa MCP answer into ``key: value`` pairs and fenced TSV tables.

    ``tables`` is a list of row lists (first row is the header). ``error`` is the
    server's ``error:`` line when it sent one.
    """
    kv: dict[str, str] = {}
    sections: dict[str, dict[str, str]] = {}
    heading = ""
    tables: list[list[list[str]]] = []
    table_types: list[str | None] = []
    table_sources: list[str | None] = []
    statement_type: str | None = None
    statement_source: str | None = None
    current: list[list[str]] | None = None
    for raw in (text or "").splitlines():
        line = raw.rstrip("\r")
        if current is not None:
            if line.startswith("```"):
                tables.append(current)
                table_types.append(statement_type)
                table_sources.append(statement_source)
                statement_type = None
                statement_source = None
                current = None
            elif line.strip():
                current.append(line.split("\t"))
            continue
        if line.startswith("```"):
            current = []
            continue
        h = _HEADING.match(line)
        if h:
            heading = h.group(1)
            continue
        m = _KV.match(line)
        if m:
            kv.setdefault(m.group(1), m.group(2).strip())
            sections.setdefault(heading, {}).setdefault(m.group(1), m.group(2).strip())
            if m.group(1) == "statement_type":
                statement_type = m.group(2).strip()
            elif m.group(1) == "source" and statement_type is not None:
                statement_source = m.group(2).strip()   # this table's own source (the server names it per table)
    if current:
        tables.append(current)
        table_types.append(statement_type)
        table_sources.append(statement_source)
    return Parsed(kv, tables, kv.get("error"), sections, table_types, tuple(table_sources))


def table_or_record(parsed: Parsed, heading: str, key: str) -> list[list[str]]:
    """The first TSV table, or - when the server sent a one-row list as a record - that record
    as a one-row table. ``key`` is a column every row has; [] when there is neither."""
    if parsed.tables:
        return parsed.tables[0]
    record = parsed.sections.get(heading) or {}
    if key in record:
        return [list(record.keys()), list(record.values())]
    return []


# ------------------------------------------------------------------ helpers

def to_bist_code(symbol: str) -> str:
    """``KCHOL.IS`` -> ``KCHOL``; anything that is not a BIST symbol raises NoMarketDataError."""
    _ensure_enabled()
    sym = (symbol or "").strip().upper()
    if not sym.endswith(".IS"):
        raise NoMarketDataError(symbol, detail="borsa_mcp yalnız BIST (.IS) sembollerine bakar")
    code = sym[: -len(".IS")]
    if not _BIST_CODE.match(code):
        raise NoMarketDataError(symbol, detail="borsa_mcp yalnız BIST (.IS) sembollerine bakar")
    return code


def _canonical(code: str) -> str:
    return f"{code}.IS"


def _checked(symbol: str, result: ToolResult, what: str) -> Parsed:
    """Parse one result; an error or an empty answer is "no data" (or an outage)."""
    if result.is_error:
        low = result.text.lower()
        if any(h in low for h in _NOT_FOUND_HINTS):
            raise NoMarketDataError(symbol, detail=f"Borsa MCP {what}: {_short(result.text)}")
        raise VendorUnavailableError(f"Borsa MCP {what} failed: {_short(result.text)}")
    parsed = parse_response(result.text)
    if parsed.error:
        if any(h in parsed.error.lower() for h in _NOT_FOUND_HINTS):
            raise NoMarketDataError(symbol, detail=f"Borsa MCP {what}: {_short(parsed.error)}")
        # Anything else is the server's own upstream (Mynet, KAP...) failing: not an answer about the symbol.
        raise VendorUnavailableError(f"Borsa MCP {what} upstream error: {_short(parsed.error)}")
    return parsed


def _src_label(names: list[str], cached_on: str | None) -> str:
    """``Borsa MCP (isyatirim)``, ``Borsa MCP (isyatirim, önbellek 2026-12-09)``, ``Borsa MCP (yfinance yedeği)``."""
    parts = [n for n in names if n]
    if cached_on:
        parts.append(f"önbellek {cached_on}")
    return f"{SOURCE} ({', '.join(parts)})" if parts else SOURCE


def _statement_label(raw: str | None) -> str:
    """How a statement's source reads in the header: Is Yatirim, Mynet (the second source) or the server's
    Yahoo fallback. ``mynet, ikinci kaynak`` keeps Mynet visibly apart from the primary source."""
    raw = (raw or "").strip()
    if _statement_source_is_primary(raw):
        return "isyatirim"
    if raw.lower() in _SECOND_STATEMENT_SOURCES:
        return f"{raw.lower()}, ikinci kaynak"
    return f"{raw or 'bilinmeyen kaynak'} yedeği"


_KIND_NAMES = {"balance": "bilanço", "income": "gelir tablosu", "cashflow": "nakit akışı"}
_SOURCE_NAMES = {"borsapy": "İş Yatırım", "isyatirim": "İş Yatırım", "mynet": "Mynet (ikinci kaynak)",
                 "yfinance": "Yahoo (yedek)"}


def _sources_are_mixed(sources: dict | None) -> bool:
    return len({_statement_label(s) for s in (sources or {}).values()}) > 1


def _mixed_note(sources: dict) -> str:
    parts = "; ".join(f"{_KIND_NAMES.get(k, k)}: {_SOURCE_NAMES.get((v or '').lower(), v)}" for k, v in sources.items())
    return (f"Kaynaklar karışık ({parts}): tablolar arası oranlar dikkatle okunmalı; "
            "Yahoo nakit akışı çeyreklik değerdir, İş Yatırım ve Mynet tabloları yılbaşından kümülatiftir.")


def _src(*parsed: "Parsed", cached_on: str | None = None) -> str:
    """The server's own ``source:`` per answer (plus the cache date), so what it took from a
    fallback or from the cache is not passed off as fresh Is Yatirim / KAP data."""
    seen: list[str] = []
    for p in parsed:
        s = (p.sections.get("metadata") or {}).get("source")
        if s and s not in seen:
            seen.append(s)
    return _src_label(seen, cached_on)


def _header(title: str, label: str, tail: str = "", extra: str = "", source: str = SOURCE) -> str:
    return f"# {title} for {label}{tail} | kaynak: {source} | para birimi: {CURRENCY}{extra}\n"


def _fmt_money(cell: str) -> str:
    """A raw TRY amount as million TRY with at most one decimal; other text unchanged."""
    try:
        value = float(cell.strip()) / 1e6
    except ValueError:
        return cell.strip()
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _csv(rows: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue()


# ------------------------------------------------------------------- lookup

def search_bist_symbol(query: str) -> tuple[str, str] | None:
    """The BIST stock whose code is exactly ``query`` as (code, company name), or None.

    Used by the CLI's symbol guard to offer ``KCHOL`` -> ``KCHOL.IS``. Raises the vendor
    errors (not configured, unavailable) for the caller to treat as "could not look".
    """
    code = (query or "").strip().upper()
    if not _BIST_CODE.match(code):
        return None
    (res,) = call_tools([("search_symbol", {"query": code, "market": "bist"})])
    if res.is_error:
        return None
    parsed = parse_response(res.text)
    table = table_or_record(parsed, "matches", "symbol")
    for row in table[1:]:
        if row and row[0].strip().upper() == code:
            return code, (row[1].strip() if len(row) > 1 else code)
    return None


# ------------------------------------------------------------- fundamentals

def get_fundamentals(
    ticker: Annotated[str, "ticker symbol of the company"],
    as_of_date: Annotated[str, "analysis date in YYYY-MM-DD format"] = None,
):
    """Company overview for a BIST stock: profile, quote and valuation ratios."""
    code = to_bist_code(ticker)
    label = _canonical(code)
    withheld = withhold_live_profile(as_of_date, label)
    if withheld:
        return withheld
    # Four independent calls: one failing (the cold profile and ratio calls take ~40 s or more) must not
    # throw away what the others delivered. Profile and ratios get the longer allowance.
    specs = [
        ("get_profile", {"symbol": code, "market": "bist"}, borsa_cache.RATIOS_TTL, PROFILE_TIMEOUT_SECONDS),
        ("get_financial_ratios", {"symbol": code, "market": "bist", "ratio_set": RATIO_SET}, borsa_cache.RATIOS_TTL, RATIOS_TIMEOUT_SECONDS),
        ("get_quote", {"symbol": code, "market": "bist"}, None, None),
        ("search_symbol", {"query": code, "market": "bist"}, borsa_cache.RATIOS_TTL, None),
    ]
    with ThreadPoolExecutor(max_workers=len(specs)) as pool:
        prof, ratios, quote, match = list(pool.map(lambda sp: _attempt(sp[0], sp[1], sp[2], sp[3]), specs))
    p = parse_response(prof.result.text) if prof.result else None
    r = parse_response(ratios.result.text) if ratios.result else None
    q = parse_response(quote.result.text) if quote.result else None
    m = parse_response(match.result.text) if match.result else None

    name = None
    for row in (table_or_record(m, "matches", "symbol")[1:] if m else []):
        if row and row[0].upper() == code:
            name = row[1] if len(row) > 1 else None
    empty = parse_response("")
    pk, rk, qk = (p or empty).kv, (r or empty).kv, (q or empty).kv

    def pct(v):
        return None if v in (None, "") else f"{v}%"

    fields = [
        ("Name", name or pk.get("name")),
        ("Sector", pk.get("sector")),
        ("Industry", pk.get("industry")),
        ("Exchange", pk.get("exchange")),
        ("Price", f"{qk.get('current_price') or rk.get('current_price')} TRY" if (qk.get("current_price") or rk.get("current_price")) else None),
        ("Market Cap", f"{pk.get('market_cap') or qk.get('market_cap')} TRY" if (pk.get("market_cap") or qk.get("market_cap")) else None),
        ("PE Ratio (TTM)", rk.get("pe_ratio") or pk.get("pe_ratio") or qk.get("pe_ratio")),
        ("Price to Book", rk.get("pb_ratio") or qk.get("pb_ratio")),
        ("EV / Sales", rk.get("ev_sales")),
        ("Dividend Yield", pct(pk.get("dividend_yield") or qk.get("dividend_yield"))),
        ("52 Week High", pk.get("week_52_high") or qk.get("week_52_high")),
        ("52 Week Low", pk.get("week_52_low") or qk.get("week_52_low")),
        ("Volume (last session)", qk.get("volume")),
        ("Owner Earnings (million TRY)", rk.get("owner_earnings")),
    ]
    lines = [f"{k}: {v}" for k, v in fields if v not in (None, "")]
    missing = [(what, a.failure) for what, a in (("profil", prof), ("oranlar", ratios), ("kota", quote)) if a.failure]
    if len(lines) <= 1:
        reasons = "; ".join(f"{what}: {why}" for what, why in missing) or "boş yanıt"
        if missing and not all(any(h in (why or "").lower() for h in _NOT_FOUND_HINTS) for _, why in missing):
            raise VendorUnavailableError(f"Borsa MCP fundamentals unavailable ({reasons})")
        raise NoMarketDataError(ticker, label, f"Borsa MCP returned no usable profile fields ({reasons})")
    note = ("\n\nNot: Tutarlar TRY'dir. Borsa MCP yanıtı TMS 29 (enflasyon muhasebesi) durumunu belirtmiyor. "
            "Fiyat/piyasa değeri/F-K Yahoo kaynaklıdır, oranlar İş Yatırım kaynaklıdır.\n\n"
            "Not: Borsa MCP'nin otomatik DCF çıktısı güvenilir bulunmadığı için verilmedi; içsel değer ya da "
            "hedef fiyat türetme için kullanılacak model verisi yok.")
    if missing:
        note += ("\n\nNot: Bu özetin şu parçaları alınamadı: " + "; ".join(f"{what} ({why})" for what, why in missing)
                 + ". Eksik parçaya dayanan yorum yapma; değer uydurma, 'veride yok' yaz.")
    sector_text = sector_note(pk.get("sector"))
    if sector_text:
        note += "\n\n" + sector_text
    context = _context_block(name or pk.get("name"), pk.get("sector"), pk.get("market_cap") or qk.get("market_cap"),
                             _macro_context_lines())
    src = _src_label([n for n in dict.fromkeys(
        (a.result and (parse_response(a.result.text).sections.get("metadata") or {}).get("source")) or ""
        for a in (prof, ratios, quote)) if n], _oldest([prof.cached_on, ratios.cached_on, match.cached_on]))
    extra = (" | eksik: " + ", ".join(what for what, _ in missing)) if missing else ""
    return _header("Company Fundamentals", label, extra=extra, source=src) + "\n" + "\n".join(lines) + note + "\n\n" + context


# ------------------------------------------------- sector note, live context

# Sectors (as Borsa MCP's profile spells them, compared lower-case) whose consolidated statements hold
# a financial arm, so liquidity ratios built from current assets/liabilities say nothing there. Kept
# short and explicit on purpose; extend it only with sectors seen in real profiles.
FINANCIAL_SECTOR_KEYWORDS = (
    "mali kuruluş", "banka", "sigorta", "emeklilik", "holding", "finansal kiralama", "faktoring",
    "aracı kurum", "yatırım ortaklığ", "financial", "bank", "insurance",
)


def sector_note(sector: str | None) -> str:
    """A reading note for statements of financial companies/holdings, or "" for any other sector."""
    norm = borsa_summary._norm(sector or "")
    if not norm or not any(k in norm for k in FINANCIAL_SECTOR_KEYWORDS):
        return ""
    return (f"Not (sektör: {sector}): konsolide tabloda finans kuruluşu bulunduğu için cari oran, çalışma "
            "sermayesi ve net borç bu şirkette sağlıklı ölçü değildir; bunlara dayalı likidite yorumu yapma. "
            "Ana ortaklığa ait özkaynağa ve net kâra, varsa segment bilgisine bak.")


def _sector_of(code: str) -> str | None:
    """The company's sector from the (24 h cached) profile; None when it cannot be had.

    One attempt with the profile allowance, shared with a concurrent ``get_fundamentals`` call (the
    two agent tools ask at the same moment); a failure leaves a marker, so it is not asked twice.
    """
    try:
        got = _attempt("get_profile", {"symbol": code, "market": "bist"}, borsa_cache.RATIOS_TTL, PROFILE_TIMEOUT_SECONDS)
    except VendorNotConfiguredError:
        return None
    if got.result is None:
        return None
    return parse_response(got.result.text).kv.get("sector") or None


def _fx_context() -> list[str]:
    """USD/TRY and EUR/TRY as lines for the context block; [] when the quote cannot be had."""
    try:
        got = _call_cached([("get_quote", {"symbol": "USD", "market": "fx"}, None),
                            ("get_quote", {"symbol": "EUR", "market": "fx"}, None)])
    except (VendorUnavailableError, VendorNotConfiguredError, NoMarketDataError):
        return []
    lines = []
    for (res, _), pair in zip(got, ("USD/TRY", "EUR/TRY")):
        if res.is_error:
            continue
        rate = parse_response(res.text).sections.get("rates") or {}
        if rate.get("last"):
            when = f" (kayıt tarihi {rate['as_of']})" if rate.get("as_of") else ""
            lines.append(f"{pair}: {rate['last']}{when}")
    return lines


CONTEXT_CLOSING = ("Kur, faiz, enflasyon, iştirak listesi ve benzeri güncel bilgiler için yalnız bu veriyi kullan; "
                   "veride yoksa 'veride yok' yaz, hatırladığın değeri kullanma.")


def _macro_context_lines() -> list[str]:
    """The latest Turkish CPI line for the context block; [] when it cannot be had (never invented).

    There is no policy-rate line: no EVDS series could be confirmed to be the policy rate itself
    (docs/borsa-mcp/evds-seriler.md), and a line is only written for data that is really there.
    """
    try:
        today = borsa_cache.now().date()
        rows, _source = _inflation_rows("tufe", today, today - timedelta(days=120))
    except (VendorUnavailableError, VendorNotConfiguredError, NoMarketDataError, ValueError):
        return []
    if not rows:
        return []
    month, annual, monthly = rows[-1]
    lines = [f"Son TÜFE: yıllık %{annual}, aylık %{monthly} ({month:%Y-%m} dönemi; kaynak TCMB)"]
    # Interest rates need the server's EVDS key; without it (or on any failure) there is simply no line.
    for alias, text in (("tr_policy_rate", "TCMB politika faizi (aylık seri, ay sonu değeri)"),
                        ("tr_funding_cost", "TCMB ağırlıklı ortalama fonlama maliyeti (politika faizi değildir)")):
        try:
            code, _title, _freq, lag, widen = TR_EVDS[alias]
            args = {"action": "series", "series_code": code, "end_date": today.isoformat(),
                    "start_date": (today - timedelta(days=30 + widen)).isoformat()}
            ((res, _),) = _call_cached([("get_evds_data", args, borsa_cache.EVDS_TTL)], timeout=EVDS_TIMEOUT_SECONDS)
            table = [t for t in parse_response(res.text).tables if len(t) >= 2] if not res.is_error else []
            if not table or [h.strip().lower() for h in table[0][0]] != ["tarih", "deger"]:
                continue
            cutoff = (today - timedelta(days=lag)).isoformat()
            points = sorted((r[0].strip()[:10], r[1].strip()) for r in table[0][1:] if len(r) > 1 and r[1].strip() and r[0].strip()[:10] <= cutoff)
            if points:
                lines.append(f"{text}: %{points[-1][1]} ({points[-1][0]}; kaynak TCMB EVDS)")
        except (VendorUnavailableError, VendorNotConfiguredError, NoMarketDataError, ValueError):
            continue
    return lines


def _context_block(name, sector, market_cap, extra_lines: list[str] | None = None) -> str:
    """"Güncel bağlam": what the model must not recite from memory (exchange rates, company, macro)."""
    lines = [f"## Güncel bağlam (kod tarafından üretildi; çekim: {borsa_cache.now():%Y-%m-%d})"]
    fx = _fx_context()
    lines += fx or ["Kur: alınamadı (bu koşuda kur verisi yok; kur uydurma)."]
    who = [p for p in (f"Şirket: {name}" if name else "", f"Sektör: {sector}" if sector else "") if p]
    try:
        cap = f"Piyasa değeri: {float(str(market_cap).split()[0]) / 1e9:.1f} milyar TRY" if market_cap else ""
    except ValueError:
        cap = ""
    if cap:
        who.append(cap)
    if who:
        lines.append(" | ".join(who))
    lines += list(extra_lines or [])
    lines.append(CONTEXT_CLOSING)
    return "\n".join(lines)


def _text_field(text: str, label: str) -> str | None:
    m = re.search(rf"^{re.escape(label)}:[ 	]*(.+?)[ 	]*$", text or "", re.MULTILINE)
    return m.group(1) if m else None


def add_context_to_fallback(ticker: str, text: str, as_of_date: str | None = None) -> str:
    """The sector note and the "Güncel bağlam" block for a BIST company whose overview came from
    another vendor (Yahoo, when Borsa MCP's profile or ratios could not be had).

    The note and the block do not depend on where the profile came from: the exchange rates, CPI and
    policy rates are Borsa MCP's own and the sector note only reads the company's sector. The sector
    is taken from Borsa MCP's profile when that can be had, otherwise from the overview's own
    ``Sector:`` line; with no sector the note is left out and the block still goes in. A historical
    run gets nothing (the live context would leak the present). Never raises: a failure returns ``text``.
    """
    try:
        code = to_bist_code(ticker)
        if withhold_live_profile(as_of_date, _canonical(code)):
            return text
        sector = _sector_of(code) or _text_field(text, "Sector")
        parts = [text.rstrip()]
        note = sector_note(sector)
        if note:
            parts.append(note)
        market_cap = (_text_field(text, "Market Cap") or "").replace(",", "") or None
        parts.append(_context_block(_text_field(text, "Name"), sector, market_cap, _macro_context_lines()))
        return "\n\n".join(parts) + "\n"
    except Exception:  # noqa: BLE001  (an enrichment must never break the answer it enriches)
        logger.warning("Could not add the sector note and context block for %s", ticker, exc_info=True)
        return text


# --------------------------------------------------------------- statements

_STATEMENT_NOTES = {
    "balance": "Tutarlar milyon TRY; tümü sıfır olan satırlar atıldı.",
    "income": ("Tutarlar milyon TRY (hisse başına kalemler TRY); tümü sıfır olan satırlar atıldı. "
               "Gözlem: gelir tablosu dönemleri yılbaşından itibaren KÜMÜLATİF görünüyor (Q2 = ilk 6 ay, Q3 = ilk 9 ay, Q4 = yıl)."),
    "cashflow": ("Tutarlar milyon TRY; tümü sıfır olan satırlar atıldı. "
                 "Gözlem: nakit akışı dönemleri yılbaşından itibaren KÜMÜLATİF görünüyor."),
}


# A statement whose newest period ended more than this long ago is stale (the upstream sometimes serves
# an old cut): quarterly filings land within ~2 months of the period end, annual ones within ~3.
STATEMENT_MAX_AGE_DAYS = 200

_statement_cache: dict[tuple, tuple[float, object]] = {}   # (monotonic time, StatementSet or the error raised)
_statement_locks: dict[tuple, threading.Lock] = {}
_cache_guard = threading.Lock()


_period_end = borsa_summary.period_end   # kept under its old name (tests, staleness check)


def clear_statement_cache() -> None:
    """Forget the in-memory answers (the disk cache is left alone)."""
    with _cache_guard:
        _statement_cache.clear()


class StatementSet(NamedTuple):
    tables: dict            # kind ("balance"/"income"/"cashflow") -> rows, first row is the header
    source: str             # for the header, e.g. "Borsa MCP (isyatirim, önbellek 2026-12-09)"
    cached_on: str | None   # fetch date when it came from the disk cache, else None
    sources: dict = {}      # kind -> the server's name for that table's source ("borsapy" / "mynet" / "yfinance")


# The server names its source ``borsapy`` (it scrapes Is Yatirim) or ``isyatirim``; anything else on a
# statement answer (``yfinance``) means the server's own fallback filled it in.
_PRIMARY_STATEMENT_SOURCES = ("borsapy", "isyatirim")
# Mynet is the server's second source: not the primary, and not "just a backup" either (its figures were
# measured against Is Yatirim's), so it is labelled apart.
_SECOND_STATEMENT_SOURCES = ("mynet",)


def _statement_source_is_primary(raw: str | None) -> bool:
    return (raw or "").strip().lower() in _PRIMARY_STATEMENT_SOURCES


def _stored_set(record: dict) -> StatementSet | None:
    """A StatementSet from a disk record, or None when its content is not what we wrote."""
    content = record.get("content")
    if not isinstance(content, dict) or not content:
        return None
    tables = {}
    for kind, rows in content.items():
        if not (isinstance(rows, list) and rows and all(isinstance(r, list) for r in rows)):
            return None
        tables[kind] = rows
    on = borsa_cache.fetched_on(record)
    sources = _record_sources(record, tables)
    return StatementSet(tables, _src_label(_label_list(sources), on), on, sources)


def _record_sources(record: dict, tables: dict) -> dict:
    """kind -> source name of a disk record. Records written before the per-table field hold one ``source``."""
    stored = record.get("sources")
    fallback = str(record.get("source") or "borsapy")
    if not isinstance(stored, dict):
        stored = {}
    return {kind: str(stored.get(kind) or fallback) for kind in tables}


def _label_list(sources: dict) -> list[str]:
    """The distinct header labels of a set's sources, in table order."""
    out: list[str] = []
    for raw in sources.values():
        label = _statement_label(raw)
        if label not in out:
            out.append(label)
    return out


def _record_ttl(record: dict | None):
    """How long a stored statement record counts as fresh: 7 days when İş Yatırım delivered every table,
    24 hours when any table came from Mynet or Yahoo (so İş Yatırım is asked again the next day)."""
    content = record.get("content") if isinstance(record, dict) else None
    if isinstance(content, dict) and content:
        sources = _record_sources(record, content)
        if not all(_statement_source_is_primary(s) for s in sources.values()):
            return borsa_cache.STATEMENTS_SECONDARY_TTL
    return borsa_cache.STATEMENTS_TTL


def _live_statement_fetch(ticker: str, code: str, quarterly: bool) -> tuple[dict, str | None, str, dict]:
    """One live ``statement_type=all`` call: (tables, newest period label, server source, kind -> source).

    The server names the source of every table (``source:`` after its ``statement_type:``); an answer
    without per-table lines (an older server) gives every table the metadata source."""
    args = {"symbol": code, "market": "bist", "period": "quarterly" if quarterly else "annual",
            "statement_type": "all"}
    if quarterly:
        args["last_n"] = 8
    (res,) = call_tools([("get_financial_statements", args)], timeout=STATEMENT_TIMEOUT_SECONDS)
    parsed = _checked(ticker, res, "financial statements")
    tables = {kind: table for kind, table in zip(parsed.table_types, parsed.tables) if kind}
    meta_source = (parsed.sections.get("metadata") or {}).get("source") or ""
    own = dict(zip(parsed.table_types, parsed.table_sources or ()))
    sources = {kind: own.get(kind) or meta_source for kind in tables}
    if not tables:
        raise NoMarketDataError(ticker, _canonical(code), "Borsa MCP returned no statement tables")
    newest_label = None
    for kind, table in tables.items():
        newest = _period_end(table[0][1]) if table and len(table[0]) > 1 else None
        if newest is not None and (date.today() - newest).days > STATEMENT_MAX_AGE_DAYS:
            raise NoMarketDataError(
                ticker, _canonical(code),
                f"Borsa MCP {kind} statement is stale: newest period {table[0][1]} ended {newest}")
        if newest_label is None and len(table[0]) > 1:
            newest_label = table[0][1]
    return tables, newest_label, meta_source, sources


def _statement_tables(ticker: str, code: str, quarterly: bool) -> StatementSet:
    """All three statements of one company, from the cheapest place that has them.

    Order: this process's memory (a few minutes: the three parallel agent tools share one answer,
    failures included) -> the disk cache (7 days) -> ONE live ``statement_type=all`` call. A live
    answer is kept on disk only when the server took it from Is Yatirim; one it filled from its own
    Yahoo fallback is used for this run but never stored. When the live call fails (or the server
    fell back), an older disk record (up to 45 days) stands in, and a failure marker keeps the next
    runs from asking again for 30 minutes. ``BORSA_MCP_REFRESH=1`` skips the TTL and the marker.
    """
    key = (code, quarterly)
    with _cache_guard:
        lock = _statement_locks.setdefault(key, threading.Lock())
    with lock:
        hit = _statement_cache.get(key)
        if hit and time.monotonic() - hit[0] < STATEMENT_CACHE_SECONDS:
            if isinstance(hit[1], BaseException):
                raise hit[1]
            return hit[1]
        try:
            outcome = _statement_outcome(ticker, code, quarterly)
        except (VendorUnavailableError, NoMarketDataError) as exc:
            outcome = exc
        _statement_cache[key] = (time.monotonic(), outcome)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _statement_outcome(ticker: str, code: str, quarterly: bool) -> StatementSet:
    name = f"statements_{code}_{'q' if quarterly else 'a'}"
    refresh = borsa_cache.refresh_requested()
    record = borsa_cache.read(name)
    if not refresh and borsa_cache.fresh(record, _record_ttl(record)):
        stored = _stored_set(record)
        if stored:
            return stored

    def old_record_or(exc: Exception) -> StatementSet:
        """An older record (<= 45 days) when there is one; otherwise the failure itself."""
        if record and borsa_cache.fresh(record, borsa_cache.STALE_OK):
            stored = _stored_set(record)
            if stored:
                logger.warning("Borsa MCP statements for %s: using the cached copy from %s (%s)",
                               code, stored.cached_on, exc)
                return stored
        raise exc

    marker = borsa_cache.read_failure(name)
    if marker:   # asked recently and it did not deliver: do not ask again yet
        reason = f"Borsa MCP statements skipped, the source failed recently ({marker.get('reason', '')})"
        if marker.get("kind") == "nodata":
            return old_record_or(NoMarketDataError(ticker, _canonical(code), reason))
        return old_record_or(VendorUnavailableError(reason))
    try:
        tables, newest, raw_source, sources = _live_statement_fetch(ticker, code, quarterly)
    except VendorUnavailableError as exc:
        borsa_cache.write_failure(name, "unavailable", str(exc))
        return old_record_or(exc)
    except NoMarketDataError as exc:
        borsa_cache.write_failure(name, "nodata", str(exc))
        return old_record_or(exc)
    # Whatever the server answered is kept with the source of every table. Tables from Is Yatirim live 7 days;
    # a set with a table from Mynet or Yahoo only 24 hours (``_record_ttl``), so the next day Is Yatirim is asked again.
    borsa_cache.write(name, {"source": raw_source, "sources": sources, "newest_period": newest, "content": tables})
    if not all(_statement_source_is_primary(s) for s in sources.values()):
        # Is Yatirim did not deliver every table: remember it, so a failed write does not mean asking again at once.
        borsa_cache.write_failure(name, "unavailable",
                                  f"server answered from another source ({', '.join(sorted(set(sources.values()))) or 'unknown'})")
    return StatementSet(tables, _src_label(_label_list(sources), None), None, sources)


def _statement(ticker, freq, as_of_date, title, kind) -> str:
    code = to_bist_code(ticker)
    label = _canonical(code)
    withheld = withhold_undated_statements(as_of_date, label, title)
    if withheld:
        return withheld
    found = _statement_tables(ticker, code, str(freq).lower() == "quarterly")
    tables, source = found.tables, found.source
    if found.sources and kind in found.sources:   # this table's own source, not the set's
        source = _src_label([_statement_label(found.sources[kind])], found.cached_on)
    table = tables.get(kind)
    if not table or len(table) < 2:
        raise NoMarketDataError(ticker, label, f"Borsa MCP returned no {title.lower()} rows")
    header, *body = table
    rows = [["Item", *[h.strip() for h in header[1:]]]]
    for row in body:
        if not row or not row[0].strip():
            continue
        cells = [c.strip() for c in row[1:]]
        if all(c in ("", "0", "0.0") for c in cells):
            continue
        per_share = "hisse başına" in row[0].lower()
        rows.append([row[0].strip(), *[c if per_share else _fmt_money(c) for c in cells]])
    if len(rows) < 2:
        raise NoMarketDataError(ticker, label, f"Borsa MCP {title.lower()} had only empty rows")
    note = _STATEMENT_NOTES[kind]
    if kind == "cashflow" and (found.sources.get(kind) or "").lower() == "yfinance":
        note = ("Tutarlar milyon TRY; tümü sıfır olan satırlar atıldı. "
                "Gözlem: bu tablo Yahoo'dan geldi ve sütunlar ÇEYREKLİK değerlerdir (yılbaşından kümülatif değil).")
    extra = f"\n# {note} Dönem tarihleri, yayın (KAP) tarihi verilmeden dönem etiketiyle gelir; TMS 29 durumu yanıtta belirtilmiyor."
    if _sources_are_mixed(found.sources):
        extra += "\n# " + _mixed_note(found.sources)
    quarterly = str(freq).lower() == "quarterly"
    blocks = []
    if kind == "balance":
        note = sector_note(_sector_of(code))
        if note:
            blocks.append(note + "\n")
    summary = borsa_summary.build(kind, tables, quarterly, found.sources or None)
    if summary:
        blocks.append(summary)
    head = _header(f"{title} data", label, f" ({freq})", source=source).rstrip("\n")
    return head + "\n" + "".join(b + "\n" for b in blocks) + extra.lstrip("\n") + "\n" + _csv(rows)


def get_balance_sheet(
    ticker: Annotated[str, "ticker symbol of the company"],
    freq: Annotated[str, "frequency of data: 'annual' or 'quarterly'"] = "quarterly",
    as_of_date: Annotated[str, "current date in YYYY-MM-DD format"] = None,
):
    """Balance sheet for a BIST stock."""
    return _statement(ticker, freq, as_of_date, "Balance Sheet", "balance")


def get_cashflow(
    ticker: Annotated[str, "ticker symbol of the company"],
    freq: Annotated[str, "frequency of data: 'annual' or 'quarterly'"] = "quarterly",
    as_of_date: Annotated[str, "current date in YYYY-MM-DD format"] = None,
):
    """Cash flow statement for a BIST stock."""
    return _statement(ticker, freq, as_of_date, "Cash Flow", "cashflow")


def get_income_statement(
    ticker: Annotated[str, "ticker symbol of the company"],
    freq: Annotated[str, "frequency of data: 'annual' or 'quarterly'"] = "quarterly",
    as_of_date: Annotated[str, "current date in YYYY-MM-DD format"] = None,
):
    """Income statement for a BIST stock."""
    return _statement(ticker, freq, as_of_date, "Income Statement", "income")


# --------------------------------------------------------------------- news

def _parse_kap_date(text: str) -> datetime | None:
    """``07 Dec 2026 08:30`` or ``07 Ara 2026 08:30`` (Turkey local time) -> aware UTC datetime, or None."""
    m = re.match(r"^\s*(\d{1,2}) ([^\W\d_]{3,})\.? (\d{4})(?: (\d{1,2}):(\d{2}))?\s*$", text or "")
    if not m or m.group(2)[:3].lower() not in _MONTHS:
        return None
    day, mon, year, hh, mm = m.groups()
    local = datetime(int(year), _MONTHS[mon[:3].lower()], int(day), int(hh or 0), int(mm or 0), tzinfo=_TURKEY)
    return local.astimezone(timezone.utc)


def _clean_title(title: str) -> str:
    """Drop Mynet's ``***KCHOL***`` marks; collapse a bulk notice that lists dozens of tickers."""
    if title.count("**") > 8:
        tail = title.rsplit("***", 1)[-1].strip()
        return f"(çoklu sembol bildirimi) {tail}"[:240]
    return re.sub(r"\*{2,}", "", title).strip()[:240]


NEWS_DETAIL_LIMIT = 5          # KAP detail calls per news request (one try each, one after the other)
NEWS_DETAIL_CHARS = 2000
BULK_SYMBOL_MAX = 5            # a notice naming more symbols than this is a routine bulletin, not the company's
_CODE = re.compile(r"[A-Z0-9]{3,6}")
_NOISE_CELL = re.compile(r"^(-{3,}|:?-{3,}:?|\[\]|\[[A-Z_]+\])$")
_ODA_KEY = re.compile(r"^oda\\?_\w+$")


def _title_codes(title: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"\*{2,3}", title or "")]
    return [p for p in parts if _CODE.fullmatch(p)]


_NAME_STOP = frozenset({"a", "ş", "as", "aş", "anonim", "şirketi", "ve", "t", "tic", "san", "sanayi", "ticaret"})


def _name_tokens(text: str) -> set[str]:
    norm = re.sub(r"[^\w\s]", " ", borsa_summary._norm(text))
    return {t for t in norm.split() if t not in _NAME_STOP and len(t) > 1}


def _issuer(title: str) -> str:
    """The company named in a KAP headline: ``***ISCTR ** TIB*** TÜRKİYE İŞ BANKASI A.Ş. (Kind)`` -> ``TÜRKİYE İŞ BANKASI A.Ş.``."""
    tail = title.rsplit("***", 1)[-1] if "***" in title else title
    return re.sub(r"\s*\(.*\)\s*$", "", tail).strip()


def _names_company(title: str, company: str | None) -> bool:
    """True when the headline's issuer is the company itself (its name's words are the issuer's words).

    A notice listing several pay-group codes of ONE company (``ISCTR, ISBTR, ISATR, ISKUR, TIB``) carries
    that company's name; a bulletin by MKK, Borsa Istanbul or SPK naming many companies does not.
    """
    issuer, mine = _name_tokens(_issuer(title)), _name_tokens(company or "")
    return bool(issuer and mine and (issuer <= mine or mine <= issuer))


def _is_bulk(title: str, symbols: str, company: str | None = None) -> bool:
    """True for a bulletin that lists many symbols at once (e.g. MKK's trading-ban notices).

    Decided by the data, not by a guess: a notice whose issuer is the company itself is the company's
    own, however many of its pay-group codes the headline lists.
    """
    if _names_company(title, company):
        return False
    try:
        listed = json.loads(symbols) if symbols.strip().startswith("[") else []
    except ValueError:
        listed = []
    return len(listed) > BULK_SYMBOL_MAX or len(_title_codes(title)) > BULK_SYMBOL_MAX


# Notices that repeat every few days and say little (coupon payments, issuance ceilings): read last.
_ROUTINE_KINDS = ("faiz içeren", "ihraç tavan", "işlem görmeye başlaması", "borçlanma aracı")  # compared after borsa_summary._norm


def _company_name(code: str) -> str | None:
    """The company's registered name from the (24 h cached) symbol search; None when it cannot be had."""
    try:
        got = _attempt("search_symbol", {"query": code, "market": "bist"}, borsa_cache.RATIOS_TTL)
    except VendorNotConfiguredError:
        return None
    if got.result is None:
        return None
    for row in table_or_record(parse_response(got.result.text), "matches", "symbol")[1:]:
        if row and row[0].strip().upper() == code and len(row) > 1:
            return row[1].strip() or None
    return None


def _pick_for_detail(specific: list, limit: int) -> list:
    """Which notices get their body fetched: the newest of each kind first (kinds that matter before
    routine ones), then the remaining newest ones. The list is newest-first and so is the result's
    tie-breaking; a run of five same-kind coupon notices no longer uses up every call."""
    firsts, rest, seen = [], [], set()
    for it in specific:
        kind = borsa_summary._norm(_bulk_kind(it[1]))
        (rest if kind in seen else firsts).append(it)
        seen.add(kind)
    routine = lambda it: any(k in borsa_summary._norm(_bulk_kind(it[1])) for k in _ROUTINE_KINDS)   # noqa: E731
    firsts = [it for it in firsts if not routine(it)] + [it for it in firsts if routine(it)]
    return (firsts + rest)[:limit]


def _bulk_kind(title: str) -> str:
    clean = title.rsplit("***", 1)[-1].strip() if "***" in title else _clean_title(title)
    m = re.search(r"\(([^()]+(?:\([^()]*\))?[^()]*)\)\s*$", clean)
    return (m.group(1) if m else clean[-80:]).strip()


def _nested_rows(line: str) -> list[str] | None:
    """Rows of a KAP page line that holds nested tables (``| | | --- | --- | | Label | Value | | Label | Value | |``).

    Empty cells separate the rows; a two-cell row is ``label: value``, a one-cell row is a heading,
    a wider row is a table row (a payment schedule's numbered rows are dropped, with a note).
    Returns None when the line is not of that shape (the caller's ordinary cell reading applies).
    """
    if line.count("| --- |") == 0 and line.count("|") < 6:
        return None
    cells = [c.strip() for c in line.split("|")]
    rows: list[list[str]] = [[]]
    for c in cells:
        if not c or _NOISE_CELL.match(c):
            if rows[-1]:
                rows.append([])
        else:
            rows[-1].append(c)
    rows = [r for r in rows if r]
    if not rows:
        return []
    out: list[str] = []
    schedule = False
    for r in rows:
        if len(r) == 1:
            out.append(r[0] if len(rows) == 1 else "")     # a lone cell inside a multi-row line is a label with no value
        elif len(r) == 2:
            if re.match(r"^Hayır( \(No\))?$", r[1]):
                continue                                    # 'Düzeltme mi ? | Hayır' flags are noise
            out.append(f"{r[0]}: {r[1]}")
        elif len(r) >= 6 and re.match(r"^\d+$", r[0]):
            schedule = True                                 # numbered payment-schedule row
        else:
            out.append(" | ".join(r))
    if schedule:
        out.append("(Ödeme/itfa planı satırları atlandı.)")
    return [o for o in out if o]


def _clean_kap_detail(text: str, limit: int = NEWS_DETAIL_CHARS) -> str:
    """The readable part of a KAP detail page: no images, no form scaffolding, label: value lines."""
    body = text or ""
    pages = re.search(r"^total_pages:\s*(\d+)", body, re.MULTILINE)
    m = re.search(r"^# .+$", body, re.MULTILINE)
    if m:
        body = body[m.end():]
    lines: list[str] = []
    seen: set[str] = set()
    for raw in body.splitlines():
        line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", raw).strip()
        if not line or re.match(r"^(summary|source|url|published_date|page|total_pages):", line):
            continue
        if line == "---" or line.startswith("*Sayfa "):      # the end of the page the server returned
            continue
        if line.startswith("|") and not re.match(r"^\|\s*oda\\?_", line):
            nested = _nested_rows(line)
            if nested is not None:
                for row_line in nested:
                    if row_line not in seen:
                        seen.add(row_line)
                        lines.append(row_line)
                continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            cells = [c for c in cells if c and not _NOISE_CELL.match(c) and not _ODA_KEY.match(c)]
            if not cells or any("İngilizce" in c and "Türkçe" in c for c in cells) or "Türkçe" in cells:
                continue
            if len(cells) >= 4:
                line = f"{cells[0]}: {cells[2]}"
            elif len(cells) == 3:
                line = f"{cells[0]}: {cells[2]}"
            else:
                continue
            if re.search(r": Hayır( \(No\))?$", line):
                continue
        if line not in seen:
            seen.add(line)
            lines.append(line)
    out = "\n".join(lines)
    out = out if len(out) <= limit else out[:limit].rstrip() + " …"
    if out and pages and int(pages.group(1)) > 1:
        out += f"\n(Bildirimin yalnız 1. sayfası okundu; toplam {pages.group(1)} sayfa.)"
    return out


def _kap_detail(news_id: str) -> str | None:
    """The cleaned body of one KAP disclosure (30 days cached), or None when it cannot be had."""
    try:
        ((res, _),) = _call_cached([("get_news", {"news_id": news_id}, borsa_cache.NEWS_DETAIL_TTL)])
    except (VendorUnavailableError, NoMarketDataError, VendorNotConfiguredError):
        return None
    if res.is_error or parse_response(res.text).error is not None:
        return None
    return _clean_kap_detail(res.text) or None


def _kap_news(ticker: str, start_date: str, end_date: str):
    """(KAP section text, source label) for the window; raises like the other Borsa MCP readers."""
    code = to_bist_code(ticker)
    label = _canonical(code)
    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    end_dt = datetime.strptime(end_date, "%Y-%m-%d")
    # The news source (Mynet) drops connections now and then; one retry rides that out.
    for attempt in (1, 2):
        ((res, news_on),) = _call_cached([("get_news", {"symbol": code, "limit": NEWS_FETCH_LIMIT}, borsa_cache.NEWS_TTL)])
        try:
            parsed = _checked(ticker, res, "news")
            break
        except VendorUnavailableError:
            if attempt == 2:
                raise
            time.sleep(NEWS_RETRY_DELAY)
    table = table_or_record(parsed, "news", "title")
    if len(table) < 2:
        raise NoMarketDataError(ticker, label, "Borsa MCP returned no KAP disclosures")
    header = [h.strip() for h in table[0]]
    idx = {name: i for i, name in enumerate(header)}

    def cell(row, name):
        i = idx.get(name)
        return row[i].strip() if i is not None and i < len(row) else ""

    items = []
    for row in table[1:]:
        pub = _parse_kap_date(cell(row, "published_date"))
        items.append((pub, cell(row, "title"), cell(row, "source") or "KAP", cell(row, "url"),
                      cell(row, "id"), cell(row, "symbols")))
    # Borsa MCP returns only the latest disclosures, whatever window is asked for.
    # An undated disclosure cannot be placed in a window, so it is dropped.
    selected = [it for it in items if it[0] is not None and in_window(it[0], start_dt, end_dt)]
    title = "News"
    src = _src(parsed, cached_on=news_on)
    if not selected:
        gap = coverage_gap([it[0] for it in items], start_date, end_date, "Borsa MCP KAP feed", f"KAP disclosures for {label}")
        if gap:
            return gap, src
        return _header(title, label, extra=f" | pencere: {start_date}..{end_date}",
                       source=src).rstrip("\n") + f"\n\nNo KAP disclosures for {label} in this window.", src
    selected.sort(key=lambda it: it[0], reverse=True)
    company = _company_name(code)
    specific = [it for it in selected if not _is_bulk(it[1], it[5], company)]
    bulk = [it for it in selected if _is_bulk(it[1], it[5], company)]
    details: dict[str, str | None] = {}
    for it in _pick_for_detail(specific, NEWS_DETAIL_LIMIT):
        details[it[4]] = _kap_detail(it[4]) if it[4] else None
    out = [_header(title, label, extra=f" | pencere: {start_date}..{end_date} | saatler UTC", source=src).rstrip("\n"), ""]
    titles_only = [it for it in specific if not details.get(it[4])]
    if titles_only:
        out += ["Not: Aşağıda 'içerik alınamadı' ya da yalnız başlığı olan bildirimlerin içeriğini tahmin etme; "
                "başlıktan çıkarım yapma, içeriği bilinmiyor de.", ""]
    for it in specific:
        pub, headline, source, url, news_id, _symbols = it
        out.append(f"### {_clean_title(headline)} (source: {source}, {pub:%Y-%m-%d %H:%M} UTC)")
        if url:
            out.append(f"Link: {url}")
        body = details.get(news_id)
        if body:
            out += ["İçerik (KAP bildiriminden):", body]
        elif news_id in details:
            out.append("İçerik alınamadı.")
        else:
            out.append("Yalnız başlık var; içeriği tahmin etme.")
        out.append("")
        if not body:
            coverage.note(f"KAP bildirimi içeriği okunmadan: {_clean_title(headline)} ({pub:%Y-%m-%d})")
    if bulk:
        kinds: dict[str, list[datetime]] = {}
        for it in bulk:
            kinds.setdefault(_bulk_kind(it[1]), []).append(it[0])
        for kind, days in kinds.items():
            out.append(f"Toplu duyuru (şirkete özel değil, ayrıntısı çekilmedi): {kind} "
                       f"({len(days)} adet, en yeni {max(days):%Y-%m-%d})")
        out.append("")
    return "\n".join(out), src


def _yahoo_press(ticker: str, start_date: str, end_date: str) -> str:
    return yahoo_news.get_news_yfinance(ticker, start_date, end_date)


def _press_news(ticker: str, start_date: str, end_date: str) -> str | None:
    """Yahoo's press coverage as a section, or None when it is unavailable."""
    try:
        text = _yahoo_press(ticker, start_date, end_date)
    except Exception:  # noqa: BLE001  (the press section is optional; any failure leaves it out)
        return None
    if not isinstance(text, str) or not text.strip() or text.lstrip().startswith("<"):
        return None
    return text.strip()


def get_news(
    ticker: Annotated[str, "ticker symbol of the company"],
    start_date: Annotated[str, "Start date in yyyy-mm-dd format"],
    end_date: Annotated[str, "End date in yyyy-mm-dd format"],
):
    """KAP disclosures (with their content) plus Yahoo press news for a BIST stock, in two sections.

    Either section may stand alone; with both unavailable the KAP error is raised (the router then
    tries its next vendor).
    """
    to_bist_code(ticker)       # a non-BIST symbol fails here, before any source is asked
    kap_error: Exception | None = None
    kap_text = kap_src = None
    try:
        kap_text, kap_src = _kap_news(ticker, start_date, end_date)
    except (VendorUnavailableError, NoMarketDataError) as exc:
        kap_error = exc
    press = _press_news(ticker, start_date, end_date)
    if kap_text is None and press is None:
        raise kap_error  # type: ignore[misc]
    if kap_text is None:
        label = _canonical(to_bist_code(ticker))
        return (f"# News for {label} | kaynak: Yahoo (KAP bildirimleri alınamadı: {kap_error}) | pencere: {start_date}..{end_date}\n\n"
                f"## Basın haberleri (Yahoo)\n\n{press}\n")
    if press is None:
        return kap_text
    head, _, rest = kap_text.partition("\n")
    head = re.sub(r"\| kaynak: [^|\n]+?\s*\|", f"| kaynak: {kap_src} + Yahoo |", head, count=1)
    return f"{head}\n\n## KAP bildirimleri ({kap_src})\n{rest.strip(chr(10))}\n\n## Basın haberleri (Yahoo)\n\n{press}\n"


# ------------------------------------------------------------------- prices

def get_stock_data(
    symbol: Annotated[str, "ticker symbol of the company"],
    start_date: Annotated[str, "Start date in yyyy-mm-dd format"],
    end_date: Annotated[str, "End date in yyyy-mm-dd format"],
):
    """Daily OHLCV for a BIST stock (split/dividend adjusted)."""
    code = to_bist_code(symbol)
    label = _canonical(code)
    datetime.strptime(start_date, "%Y-%m-%d")
    datetime.strptime(end_date, "%Y-%m-%d")
    (res,) = call_tools([("get_historical_data", {
        "symbol": code, "market": "bist", "start_date": start_date, "end_date": end_date, "adjust": True})])
    parsed = _checked(symbol, res, "historical data")
    table = table_or_record(parsed, "data", "date")
    if len(table) < 2:
        raise NoMarketDataError(symbol, label, f"Borsa MCP returned no rows between {start_date} and {end_date}")
    header = [h.strip().lower() for h in table[0]]
    want = ["date", "open", "high", "low", "close", "volume"]
    if any(w not in header for w in want):
        raise NoMarketDataError(symbol, label, f"unexpected Borsa MCP price columns: {header}")
    pos = [header.index(w) for w in want]
    rows = [["Date", "Open", "High", "Low", "Close", "Volume"]]
    for r in table[1:]:
        if len(r) <= max(pos):
            continue
        cells = [r[i].strip() for i in pos]
        cells[0] = cells[0][:10]
        rows.append(cells)
    if len(rows) < 2:
        raise NoMarketDataError(symbol, label, "Borsa MCP price rows were unreadable")
    raw = (parsed.sections.get("metadata") or {}).get("source") or ""
    price_source = _src_label([raw if raw in ("", "borsapy") else f"{raw} yedeği"], None)
    head = _header("Stock data", label, f" from {start_date} to {end_date}", " | düzeltilmiş fiyatlar",
                   source=price_source).rstrip("\n")
    return f"{head}\n# Total records: {len(rows) - 1}\n\n" + _csv(rows)


# -------------------------------------------------------------------- macro

# Aliases the model may ask for (``get_macro_indicators``), Turkey only. Anything else raises
# NoMarketDataError so the router goes on to FRED.
TR_INFLATION = {"tufe": "tufe", "tr_cpi": "tufe", "ufe": "ufe", "tr_ppi": "ufe"}
TR_FX = {
    "usdtry": ("USD", "USD/TRY (TRY per US dollar)"),
    "eurtry": ("EUR", "EUR/TRY (TRY per euro)"),
    "gram_altin": ("gram-altin", "Gram altın (TRY per gram)"),
}
# TCMB EVDS series. The codes were checked against the EVDS catalogue with ``series_info`` /
# ``series_list`` (docs/borsa-mcp/evds-seriler.md); a series whose identity could not be confirmed
# is not here. EVDS needs a free key on the *server* (EVDS_API_KEY).
TR_EVDS = {
    # alias: (code, title, frequency, days a monthly value needs to be published, extra days to ask for)
    "tr_policy_rate": ("TP.BISPOLFAIZ.TUR", "TCMB politika faizi (BIS derlemesi; ay sonu değeri, aylık seri, son değişiklik henüz yansımamış olabilir)", "Aylık", 31, 62),
    "tr_funding_cost": ("TP.APIFON4", "TCMB ağırlıklı ortalama fonlama maliyeti (politika faizine yakın bir göstergedir, politika faizinin kendisi değildir)", "İş günü", 0, 0),
    "tr_tlref": ("TP.BISTTLREF.ORAN", "BIST TLREF, TL gecelik referans faiz oranı", "İş günü", 0, 0),
    "tr_deposit_rate": ("TP.TRY.MT06", "TL mevduat faizi, toplam (akım; aylık seri)", "Aylık", 31, 62),
}
EVDS_TIMEOUT_SECONDS = 90.0   # the first EVDS call after the server starts takes over 30 s (catalogue warm-up)
MACRO_ALIASES = tuple(TR_INFLATION) + tuple(TR_FX) + tuple(TR_EVDS)
DEFAULT_MACRO_LOOKBACK_DAYS = 365
MACRO_MAX_ROWS = 30
INFLATION_PUBLICATION_DAY = 3     # month M's CPI/PPI is published on the 3rd of month M+1
REVISION_NOTE = "Değerler bugünkü hâliyle gelir; yayımlandığı tarihteki hâlinden sonradan revize edilmiş olabilir."


def _macro_alias(indicator: str) -> str:
    return re.sub(r"[\s\-]+", "_", (indicator or "").strip().lower())


def _macro_head(title: str, alias: str, source: str) -> str:
    return f"## Borsa MCP: {title} ({alias}) | kaynak: {source} |"


def _macro_table(rows: list[list[str]], columns: list[str], note: str = "") -> str:
    shown = rows[-MACRO_MAX_ROWS:]
    if len(rows) > MACRO_MAX_ROWS:
        note += f"\n_(en güncel {MACRO_MAX_ROWS} gözlem gösteriliyor, toplam {len(rows)})_"
    body = "\n".join("| " + " | ".join(r) + " |" for r in shown)
    return note + "\n\n| " + " | ".join(columns) + " |\n| " + " | ".join("---" for _ in columns) + " |\n" + body + "\n"


def _inflation_rows(alias: str, end: date, start: date):
    """([(month, annual %, monthly %)] published by ``end`` and not before ``start``, source label)."""
    args = {"data_type": "inflation", "region": "tr", "inflation_type": TR_INFLATION[alias],
            "start_date": (start - timedelta(days=62)).isoformat(), "end_date": end.isoformat()}
    ((res, on),) = _call_cached([("get_macro_data", args, borsa_cache.INFLATION_TTL)])
    parsed = _checked(alias, res, "inflation data")
    table = table_or_record(parsed, "inflation_data", "date")
    if len(table) < 2:
        raise NoMarketDataError(alias, detail="Borsa MCP returned no inflation rows")
    header = [h.strip().lower() for h in table[0]]
    if not {"date", "rate", "change"} <= set(header):
        raise NoMarketDataError(alias, detail=f"unexpected Borsa MCP inflation columns: {header}")
    di, ri, ci = header.index("date"), header.index("rate"), header.index("change")
    out = []
    for row in table[1:]:
        if len(row) <= max(di, ri, ci):
            continue
        try:
            month = date.fromisoformat(row[di].strip()[:10])
        except ValueError:
            continue
        published = (date(month.year + (month.month == 12), month.month % 12 + 1, 1)
                     + timedelta(days=INFLATION_PUBLICATION_DAY - 1))
        if published <= end and month >= start.replace(day=1):
            out.append((month, row[ri].strip(), row[ci].strip()))
    out.sort()
    return out, _src(parsed, cached_on=on)


def _macro_inflation(indicator: str, alias: str, end: date, start: date) -> str:
    rows, source = _inflation_rows(alias, end, start)
    if not rows:
        raise NoMarketDataError(indicator, detail=f"no {alias.upper()} observation published between {start} and {end}")
    name = "TÜFE (tüketici fiyatları)" if TR_INFLATION[alias] == "tufe" else "ÜFE (üretici fiyatları)"
    latest, first = rows[-1], rows[0]
    try:
        move = f" | **Yıllık oranın değişimi {first[0]:%Y-%m} → {latest[0]:%Y-%m}:** {float(latest[1]) - float(first[1]):+.2f} puan"
    except ValueError:
        move = ""
    head = (_macro_head(name, alias, source) + "\n- Units: yıllık % değişim (Annual) ve aylık % değişim (Monthly)\n- Frequency: Monthly\n"
            f"- Window: {start} to {end} (yalnızca {end} itibarıyla yayımlanmış aylar; ay M verisi M+1 ayının {INFLATION_PUBLICATION_DAY}'ünde yayımlanır)\n"
            f"- Not: {REVISION_NOTE}\n")
    summary = f"\n**Latest:** yıllık {latest[1]}%, aylık {latest[2]}% ({latest[0]:%Y-%m} dönemi){move}\n"
    return head + summary + _macro_table([[f"{m:%Y-%m}", a, c] for m, a, c in rows], ["Date", "Annual %", "Monthly %"])


def _macro_fx(indicator: str, alias: str, end: date, start: date) -> str:
    symbol, title = TR_FX[alias]
    (res,) = call_tools([("get_historical_data", {
        "symbol": symbol, "market": "fx", "start_date": start.isoformat(), "end_date": end.isoformat()})])
    parsed = _checked(indicator, res, "fx history")
    table = table_or_record(parsed, "data", "date")
    if len(table) < 2:
        raise NoMarketDataError(indicator, detail=f"Borsa MCP returned no {symbol} rows between {start} and {end}")
    header = [h.strip().lower() for h in table[0]]
    if "date" not in header or "close" not in header:
        raise NoMarketDataError(indicator, detail=f"unexpected Borsa MCP fx columns: {header}")
    di, ci = header.index("date"), header.index("close")
    points = []
    for row in table[1:]:
        if len(row) <= max(di, ci):
            continue
        day = row[di].strip()[:10]
        if start.isoformat() <= day <= end.isoformat() and row[ci].strip():
            points.append((day, row[ci].strip()))
    points.sort()
    if not points:
        raise NoMarketDataError(indicator, detail=f"no {symbol} close between {start} and {end}")
    (d0, v0), (d1, v1) = points[0], points[-1]
    try:
        delta = float(v1) - float(v0)
        summary = (f"\n**Latest:** {v1} ({d1}) | **Change from {d0} to {d1}:** {delta:+.4f} "
                   f"({delta / float(v0) * 100:+.2f}%), from {v0}\n")
    except (ValueError, ZeroDivisionError):
        summary = f"\n**Latest:** {v1} ({d1})\n"
    head = (_macro_head(title, alias, _src(parsed)) + "\n- Units: TRY\n- Frequency: Daily (gün sonu kapanışı)\n"
            f"- Window: {start} to {end}\n")
    return head + summary + _macro_table([[d, v] for d, v in points], ["Date", "Close"])


def _macro_evds(indicator: str, alias: str, end: date, start: date) -> str:
    code, title, freq, lag_days, widen_days = TR_EVDS[alias]
    args = {"action": "series", "series_code": code, "end_date": end.isoformat(),
            "start_date": (start - timedelta(days=widen_days)).isoformat()}
    ((res, on),) = _call_cached([("get_evds_data", args, borsa_cache.EVDS_TTL)], timeout=EVDS_TIMEOUT_SECONDS)
    if res.is_error and "EVDS_API_KEY" in res.text:
        raise VendorNotConfiguredError(
            "EVDS_API_KEY is not set on the Borsa MCP server (free key: evds3.tcmb.gov.tr); "
            f"'{alias}' needs it")
    parsed = _checked(indicator, res, "EVDS series")
    tables = [t for t in parsed.tables if len(t) >= 2]
    if not tables:
        raise NoMarketDataError(indicator, detail="Borsa MCP returned no EVDS rows")
    header = [h.strip().lower() for h in tables[0][0]]
    date_col = next((i for i, h in enumerate(header) if h in ("tarih", "date")), None)
    value_cols = [i for i in range(len(header)) if i != date_col]
    by_code = [i for i in value_cols if header[i].replace("_", ".") == code.lower()]
    value_col = by_code[0] if by_code else (value_cols[0] if len(value_cols) == 1 else None)
    if date_col is None or value_col is None:
        raise NoMarketDataError(indicator, detail=f"unexpected EVDS columns {header}; the series format is not guessed")
    points = []
    for row in tables[0][1:]:
        if len(row) <= max(date_col, value_col) or not row[value_col].strip():
            continue
        day = row[date_col].strip()[:10]
        # A monthly value is dated the 1st of its month but only known later: it is not shown before then.
        if day <= (end - timedelta(days=lag_days)).isoformat():
            points.append((day, row[value_col].strip()))
    points.sort()
    if not points:
        raise NoMarketDataError(indicator, detail=f"no EVDS observation for {code} up to {end}")
    (d0, v0), (d1, v1) = points[0], points[-1]
    head = (_macro_head(title, alias, _src(parsed, cached_on=on)) + f"\n- Units: %\n- Frequency: {freq}\n"
            f"- EVDS series: {code}\n- Window: {start} to {end}\n- Not: {REVISION_NOTE}\n")
    try:
        summary = f"\n**Latest:** {v1} ({d1}) | **Change from {d0} to {d1}:** {float(v1) - float(v0):+.2f} puan, from {v0}\n"
    except ValueError:
        summary = f"\n**Latest:** {v1} ({d1})\n"
    return head + summary + _macro_table([[d, v] for d, v in points], ["Date", "Value"])


def get_macro_data(
    indicator: Annotated[str, "Turkish macro alias: tufe, ufe, usdtry, eurtry, gram_altin, tr_funding_cost, tr_tlref, tr_deposit_rate"],
    as_of_date: Annotated[str, "the as-of date, yyyy-mm-dd; observations are cut at it"],
    look_back_days: Annotated[int | None, "trailing window in days; omit for one year"] = None,
):
    """A Turkish macro series from Borsa MCP in the layout of the FRED vendor.

    Unknown aliases raise NoMarketDataError (the router then asks FRED); EVDS series without the
    server's EVDS key raise VendorNotConfiguredError.
    """
    alias = _macro_alias(indicator)
    if alias not in MACRO_ALIASES:
        raise NoMarketDataError(indicator, detail=f"not a Turkish macro alias (known: {', '.join(MACRO_ALIASES)})")
    _ensure_enabled()
    end = datetime.strptime(as_of_date, "%Y-%m-%d").date()
    start = end - timedelta(days=look_back_days or DEFAULT_MACRO_LOOKBACK_DAYS)
    if alias in TR_INFLATION:
        return _macro_inflation(indicator, alias, end, start)
    if alias in TR_FX:
        return _macro_fx(indicator, alias, end, start)
    return _macro_evds(indicator, alias, end, start)
