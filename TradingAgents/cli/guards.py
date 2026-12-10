"""Guards that keep a run from spending model tokens on data that is not there.

1. ``resolve_ticker`` runs BEFORE any model call: it asks the price chain for the last days
   of the symbol. No data and no exchange suffix? Borsa MCP is asked whether the code is a
   BIST stock (KCHOL -> KCHOL.IS). Nothing anywhere: the run ends with an error and zero tokens.
2. ``DataMonitor`` watches the analysts' tool results; when the analysts are done and every
   selected core analyst (market, fundamentals) got only NO_DATA_AVAILABLE / DATA_UNAVAILABLE,
   the run stops before the research debate.
3. ``write_usage`` records the run's token and call counts as ``usage.json``.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

import typer
from langchain_core.messages import ToolMessage

from cli.display import console
from tradingagents.dataflows.errors import VendorError
from tradingagents.dataflows.router import route_to_vendor

SENTINELS = ("NO_DATA_AVAILABLE", "DATA_UNAVAILABLE")
_HAS_MARKER = re.compile(r"[.=^\-]")      # an exchange suffix, a future, an index or a pair

# The tools each core analyst reads its report from.
CORE_TOOLS = {
    "market": {"get_stock_data", "get_indicators", "get_verified_market_snapshot"},
    "fundamentals": {"get_fundamentals", "get_balance_sheet", "get_cashflow", "get_income_statement"},
}
REPORT_KEYS = {
    "market": "market_report", "social": "sentiment_report",
    "news": "news_report", "fundamentals": "fundamentals_report",
}


def is_sentinel(text) -> bool:
    return str(text or "").lstrip().startswith(SENTINELS)


def probe_prices(ticker: str, trade_date: str, days: int = 10) -> tuple[str, str]:
    """('ok'|'no_data'|'unavailable', detail) for the last ``days`` days of ``ticker`` prices."""
    start = (date.fromisoformat(trade_date) - timedelta(days=days)).isoformat()
    try:
        out = route_to_vendor("get_stock_data", ticker, start, trade_date)
    except Exception as exc:        # a vendor failing in a way the router re-raises
        return "unavailable", f"{type(exc).__name__}: {exc}"
    if not is_sentinel(out):
        return "ok", ""
    return ("no_data" if str(out).lstrip().startswith("NO_DATA_AVAILABLE") else "unavailable"), str(out)[:300]


def _lookup_bist(ticker: str):
    from tradingagents.dataflows.vendors.borsa_mcp import search_bist_symbol

    try:
        return search_bist_symbol(ticker)
    except VendorError:
        return None


def _stop(message: str) -> None:
    console.print(f"[red]{message}[/red]")
    console.print("[dim]Hiçbir LLM çağrısı yapılmadı (token: 0).[/dim]")
    raise typer.Exit(code=1)


def resolve_ticker(ticker: str, trade_date: str, *, interactive: bool, force: bool = False) -> str:
    """The ticker to analyze: as typed when it has price data, else its BIST form, else the run ends."""
    status, detail = probe_prices(ticker, trade_date)
    if status == "ok":
        return ticker
    if not _HAS_MARKER.search(ticker):
        found = _lookup_bist(ticker)
        if found:
            code, name = found
            candidate = f"{code}.IS"
            question = f"{ticker} bulunamadı; {candidate} ({name}, BIST) olarak devam edilsin mi?"
            if interactive:
                if not typer.confirm(question, default=True):
                    _stop(f"{ticker} için fiyat verisi yok ve {candidate} önerisi reddedildi.")
            else:
                console.print(f"[yellow]Uyarı: {ticker} bulunamadı; {candidate} ({name}, BIST) ile devam ediliyor.[/yellow]")
            return candidate
    if force:
        console.print(f"[yellow]Uyarı: {ticker} için fiyat verisi alınamadı ({status}); --force ile devam ediliyor.[/yellow]")
        return ticker
    if status == "unavailable":
        _stop(f"{ticker} doğrulanamadı: veri satıcılarına ulaşılamadı ({detail}). Analiz başlatılmadı; "
              "bağlantıyı kontrol edin ya da --force ile zorlayın.")
    _stop(f"{ticker} için hiçbir veri kaynağında fiyat verisi bulunamadı. Sembolü kontrol edin "
          "(BIST için .IS soneki, ör. KCHOL.IS). Analiz başlatılmadı.")
    return ticker  # unreachable: _stop raises


class DataMonitor:
    """Tracks whether the core analysts' tools returned data, from the run's tool messages."""

    def __init__(self, selected_keys):
        self.selected = list(selected_keys)
        self.results: dict[str, list[tuple[str, bool]]] = {k: [] for k in CORE_TOOLS if k in self.selected}
        self.decided = False
        self.last_close: float | None = None     # newest close any price tool returned, for the report's checks

    def observe(self, message) -> None:
        if not isinstance(message, ToolMessage):
            return
        if message.name == "get_stock_data":
            text = message.content if isinstance(message.content, str) else str(message.content)
            if not is_sentinel(text):
                from tradingagents.consistency import last_close

                self.last_close = last_close(text) or self.last_close
        for analyst, tools in CORE_TOOLS.items():
            if analyst in self.results and message.name in tools:
                content = message.content if isinstance(message.content, str) else str(message.content)
                self.results[analyst].append((message.name, is_sentinel(content)))

    def analysts_done(self, state: dict) -> bool:
        return all(state.get(REPORT_KEYS[k]) for k in self.selected if k in REPORT_KEYS)

    def empty_analysts(self) -> list[str]:
        """Core analysts that called tools and got only no-data sentinels."""
        return [a for a, calls in self.results.items() if calls and all(empty for _n, empty in calls)]

    def should_stop(self) -> bool:
        """Every selected core analyst is empty (and at least one core analyst was selected)."""
        return bool(self.results) and len(self.empty_analysts()) == len(self.results)

    def missing(self) -> list[str]:
        """The tools that returned no data, for the message."""
        return sorted({name for a in self.empty_analysts() for name, empty in self.results[a] if empty})


def write_usage(path: Path, stats: dict, *, ticker: str, trade_date: str, seconds: float,
                config: dict, stopped_early: bool = False, scorecard: dict | None = None) -> Path:
    """Write the run's token and call counts (no prices) to ``path``/usage.json."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    payload = {
        "ticker": ticker,
        "analysis_date": trade_date,
        "tokens_in": stats.get("tokens_in", 0),
        "tokens_out": stats.get("tokens_out", 0),
        "llm_calls": stats.get("llm_calls", 0),
        "tool_calls": stats.get("tool_calls", 0),
        "seconds": round(seconds, 1),
        "quick_think_llm": config.get("quick_think_llm"),
        "deep_think_llm": config.get("deep_think_llm"),
        "stopped_early": stopped_early,
    }
    if scorecard:      # the scoring call's own tokens (they are in the totals above too); absent without a scorecard
        payload["scorecard"] = scorecard
    target = path / "usage.json"
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return target
