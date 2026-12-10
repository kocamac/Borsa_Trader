"""Which vendor served each data item of a run, for the report's data-coverage summary.

``route_to_vendor`` records every call here: what was asked, which vendors it tried and how
each answered. The recorder is process-wide and thread-safe (the analysts run in parallel);
a run calls ``reset()`` first and ``summary()`` when it is done.
"""

from __future__ import annotations

import re
import threading

_lock = threading.Lock()
_calls: list[dict] = []
_notes: list[str] = []

# Status words as the report shows them.
ARRIVED, MISSING, UNREACHABLE = "geldi", "yok", "ulaşılamadı"

VENDOR_NAMES = {
    "borsa_mcp": "Borsa MCP", "sec_edgar": "EDGAR", "yfinance": "Yahoo", "alpha_vantage": "Alpha Vantage",
    "fred": "FRED", "polymarket": "Polymarket",
}

ITEMS = {
    "get_stock_data": "Fiyat verisi (OHLCV)",
    "get_indicators": "Teknik göstergeler",
    "get_fundamentals": "Şirket profili ve oranlar",
    "get_balance_sheet": "Bilanço",
    "get_income_statement": "Gelir tablosu",
    "get_cashflow": "Nakit akışı",
    "get_news": "Şirket haberleri",
    "get_global_news": "Genel piyasa haberleri",
    "get_insider_transactions": "İçeriden işlemler",
    "get_macro_indicators": "Makro göstergeler",
    "get_prediction_markets": "Tahmin piyasaları",
}


def reset() -> None:
    with _lock:
        _calls.clear()
        _notes.clear()


def note(text: str) -> None:
    """A fact about the run's data the consistency checks should look at (e.g. a KAP disclosure read by title only)."""
    with _lock:
        if text not in _notes:
            _notes.append(text)


def notes() -> list[str]:
    with _lock:
        return list(_notes)


# A vendor that says where the data really came from puts it in its first lines:
# ``# Balance Sheet data for X (quarterly) | kaynak: Borsa MCP (isyatirim, önbellek 2026-12-09) | ...``
_SOURCE_NOTE = re.compile(r"\|\s*kaynak:\s*([^|\n]+?)\s*(?:\||$)", re.MULTILINE)
BACKUP_MARK = "yedeği"   # the vendor's own fallback source filled the answer in
SECOND_MARK = "ikinci kaynak"   # Borsa MCP's second source (Mynet) filled a statement in. Its status also says "yedek", so
                                # every reader that flags backups (the web interface included) flags it too


def source_detail(result) -> str | None:
    """The ``kaynak:`` note in a vendor's answer header, or None (most vendors write none)."""
    if not isinstance(result, str):
        return None
    m = _SOURCE_NOTE.search(result[:600])
    return m.group(1).strip() if m else None


_MISSING_NOTE = re.compile(r"\|\s*eksik:\s*([^|\n]+?)\s*(?:\||$)", re.MULTILINE)


def missing_parts(result) -> list[str]:
    """The ``eksik: oranlar, kota`` note in a vendor's answer header: the parts it could not deliver."""
    if not isinstance(result, str):
        return []
    m = _MISSING_NOTE.search(result[:600])
    return [p.strip() for p in m.group(1).split(",") if p.strip()] if m else []


def record(method: str, served: str | None, status: str, attempts: list[tuple[str, str]], detail: str | None = None,
           subject: str | None = None, partial: list[str] | None = None) -> None:
    """One routed call: the vendor that served it (or None), its status, every attempt made and,
    when the answer says so, the source it really came from (`detail`)."""
    with _lock:
        _calls.append({"method": method, "served": served, "status": status,
                       "attempts": list(attempts), "detail": detail, "subject": subject,
                       "partial": list(partial or [])})
    _dump_live()


LIVE_FILE_ENV = "TRADINGAGENTS_COVERAGE_FILE"


def _dump_live() -> None:
    """With ``TRADINGAGENTS_COVERAGE_FILE`` set (the web interface does), write the table as it stands after every
    call, so a running analysis can be watched. Never raises: a run must not fail over a progress file."""
    import json
    import os

    path = os.environ.get(LIVE_FILE_ENV)
    if not path:
        return
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(summary(), fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def snapshot() -> list[dict]:
    with _lock:
        return [dict(c) for c in _calls]


def _names(vendors) -> str:
    seen = []
    for v in vendors:
        if v not in seen:
            seen.append(v)
    return " → ".join(VENDOR_NAMES.get(v, v) for v in seen)


_NAME_DETAIL = re.compile(r"^(.*?) \((.*)\)$")


def _split_component(comp: str) -> tuple[str, list[str], bool]:
    """``Borsa MCP (mynet, önbellek 2026-12-09)`` -> (``Borsa MCP``, [``mynet``], cached=True)."""
    m = _NAME_DETAIL.match(comp)
    base, detail = (m.group(1), m.group(2)) if m else (comp, "")
    parts = [d.strip() for d in detail.split(",") if d.strip()]
    cached = [d for d in parts if d.startswith("önbellek ")]
    return base, [d for d in parts if not d.startswith("önbellek ")], cached


def _merge_details(names: list[str]) -> list[str]:
    """``Borsa MCP (tcmb)`` and ``Borsa MCP (borsapy)`` read better as ``Borsa MCP (tcmb, borsapy)``.

    A composite source (``Borsa MCP (mynet) + Yahoo``) is merged with the same composite from another
    call of the same item; when one call came from the cache and another was live, the source appears
    once: ``Borsa MCP (mynet, önbellek 2026-12-09 ve canlı) + Yahoo``.
    """
    order: list[tuple[str, ...]] = []
    groups: dict[tuple[str, ...], list[dict]] = {}
    for name in names:
        comps = [_split_component(c) for c in name.split(" + ")]
        key = tuple(c[0] for c in comps)
        if key not in groups:
            order.append(key)
            groups[key] = [{"details": [], "cache": [], "live": False} for _ in comps]
        for slot, (_base, details, cached) in zip(groups[key], comps):
            for d in details:
                if d not in slot["details"]:
                    slot["details"].append(d)
            for c in cached:
                if c not in slot["cache"]:
                    slot["cache"].append(c)
            if not cached:
                slot["live"] = True
    out = []
    for key in order:
        parts = []
        for base, slot in zip(key, groups[key]):
            details = list(slot["details"])
            if slot["cache"]:
                details.append(slot["cache"][-1] + (" ve canlı" if slot["live"] else ""))
            parts.append(f"{base} ({', '.join(details)})" if details else base)
        out.append(" + ".join(parts))
    return out


def summary(calls: list[dict] | None = None) -> list[dict]:
    """One row per data item: {"item", "source", "status"}, in a fixed order."""
    calls = snapshot() if calls is None else calls
    rows = []
    for method, label in ITEMS.items():
        mine = [c for c in calls if c["method"] == method]
        if not mine:
            continue
        served = [c for c in mine if c["status"] == ARRIVED]
        if served:
            partial = len(served) < len(mine) or any(c.get("partial") for c in served)
            sources = []
            for c in served:
                name = c.get("detail") or VENDOR_NAMES.get(c["served"], c["served"])
                if name not in sources:
                    sources.append(name)
            sources = _merge_details(sources)
            backup = any(BACKUP_MARK in s for s in sources)
            second = any(SECOND_MARK in s for s in sources)
            status = (ARRIVED + (" (yedek kaynak)" if backup else " (ikinci kaynak, yedek)" if second else "")
                      + (" (kısmen)" if partial else ""))
            row = {"item": label, "source": " → ".join(sources), "status": status}
            if partial:
                row["missing"] = ([c["subject"] for c in mine if c["status"] != ARRIVED and c.get("subject")]
                                  + [m for c in served for m in c.get("partial") or []])
            rows.append(row)
        else:
            tried = [v for c in mine for v, _ in c["attempts"]]
            status = UNREACHABLE if any(c["status"] == UNREACHABLE for c in mine) else MISSING
            rows.append({"item": label, "source": _names(tried) or "-", "status": status})
    return rows


def as_markdown(rows: list[dict]) -> str:
    if not rows:
        return ""
    lines = ["## Veri kapsamı", "", "| Veri kalemi | Kaynak | Durum |", "|---|---|---|"]
    lines += [f"| {r['item']} | {r['source']} | {r['status']} |" for r in rows]
    return "\n".join(lines) + "\n\n"
