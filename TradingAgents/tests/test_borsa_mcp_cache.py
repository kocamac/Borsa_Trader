"""Borsa MCP disk cache, failure markers, switches and source transparency.

The MCP session is mocked (``mcp`` fixture of test_borsa_mcp_vendor); the cache directory is a
per-test temporary one (conftest). Time moves by patching ``borsa_cache.now``.
"""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta

import pytest

from tests.test_borsa_mcp_vendor import BALANCE, INCOME, META, _fresh_statement_cache, mcp, _news  # noqa: F401
from tradingagents.dataflows import coverage
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors import borsa_cache, borsa_mcp as bm
from tradingagents.dataflows.vendors.borsa_mcp import ToolResult

ALL3 = BALANCE + INCOME.replace(META, "")
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr(borsa_cache, "now", lambda: state["now"])

    def advance(**kw):
        state["now"] = state["now"] + timedelta(**kw)
        bm.clear_statement_cache()   # a later run: the process memory is gone, the disk stays

    state["advance"] = advance
    return state


def _stmt_files():
    return sorted(p.name for p in borsa_cache.cache_dir().glob("*.json"))


# ------------------------------------------------------------ statements

@pytest.mark.unit
def test_live_statements_are_stored_and_the_next_run_reads_the_disk(mcp, clock):
    mcp.reply = ToolResult(ALL3, False)
    first = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert "kaynak: Borsa MCP (isyatirim) |" in first and "önbellek" not in first
    assert _stmt_files() == ["statements_KCHOL_q.json"]
    bm.clear_statement_cache()
    again = bm.get_income_statement("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1
    assert "kaynak: Borsa MCP (isyatirim, önbellek 2026-12-09) |" in again
    assert "Satış Gelirleri,2002352,1180496" in again


@pytest.mark.unit
def test_statements_expire_after_seven_days(mcp, clock):
    mcp.reply = ToolResult(ALL3, False)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    clock["advance"](days=6, hours=23)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1
    clock["advance"](hours=2)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 2


@pytest.mark.unit
def test_an_answer_the_server_took_from_yahoo_is_kept_with_its_source_for_a_day_only(mcp, clock):
    # Changed with the Mynet second source: a set from Yahoo/Mynet used to be thrown away after the run;
    # it is now stored WITH its source and for 24 hours, so the next day Is Yatirim is asked again.
    mcp.reply = ToolResult(ALL3.replace("source: borsapy", "source: yfinance"), False)
    out = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert "kaynak: Borsa MCP (yfinance yedeği) |" in out and "TOPLAM VARLIKLAR" in out
    record = json.loads((borsa_cache.cache_dir() / "statements_KCHOL_q.json").read_text(encoding="utf-8"))
    assert record["source"] == "yfinance" and record["sources"] == {"balance": "yfinance", "income": "yfinance"}
    bm.clear_statement_cache()
    again = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)       # same day: the disk answers, and says what it holds
    assert "kaynak: Borsa MCP (yfinance yedeği, önbellek 2026-12-09) |" in again
    assert len(mcp.calls) == 1
    clock["advance"](hours=25)                                         # not the 7 days of an Is Yatirim record
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 2


@pytest.mark.unit
def test_a_primary_record_still_lives_seven_days_and_keeps_its_label(mcp, clock):
    mcp.reply = ToolResult(ALL3, False)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    record = json.loads((borsa_cache.cache_dir() / "statements_KCHOL_q.json").read_text(encoding="utf-8"))
    assert record["source"] == "borsapy" and set(record["sources"].values()) == {"borsapy"}
    clock["advance"](days=6)
    assert "önbellek 2026-12-09" in bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1


@pytest.mark.unit
@pytest.mark.parametrize("days_old,used", [(8, True), (44, True), (46, False)])
def test_an_old_record_stands_in_for_a_failed_fetch_up_to_45_days(mcp, clock, days_old, used):
    mcp.reply = ToolResult(ALL3, False)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    clock["advance"](days=days_old)
    mcp.reply = ToolResult("Internal server error", True)
    if used:
        out = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
        assert "kaynak: Borsa MCP (isyatirim, önbellek 2026-12-09) |" in out and "TOPLAM VARLIKLAR" in out
    else:
        with pytest.raises(VendorUnavailableError):
            bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 2


@pytest.mark.unit
def test_failure_marker_lasts_thirty_minutes(mcp, clock):
    mcp.reply = ToolResult("Internal server error", True)
    with pytest.raises(VendorUnavailableError):
        bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    clock["advance"](minutes=29)
    with pytest.raises(VendorUnavailableError, match="failed recently"):
        bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1
    clock["advance"](minutes=2)
    mcp.reply = ToolResult(ALL3, False)
    assert "TOPLAM VARLIKLAR" in bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 2


@pytest.mark.unit
def test_a_marker_for_missing_data_stays_a_no_data_answer(mcp, clock):
    mcp.reply = ToolResult(META, False)    # no tables: nothing for this symbol
    with pytest.raises(NoMarketDataError):
        bm.get_balance_sheet("XXXXQQ.IS", "quarterly", None)
    bm.clear_statement_cache()
    with pytest.raises(NoMarketDataError):
        bm.get_balance_sheet("XXXXQQ.IS", "quarterly", None)
    assert len(mcp.calls) == 1


@pytest.mark.unit
def test_refresh_switch_ignores_ttl_and_marker(mcp, clock, monkeypatch):
    mcp.reply = ToolResult(ALL3, False)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    monkeypatch.setenv("BORSA_MCP_REFRESH", "1")
    bm.clear_statement_cache()
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 2                       # fresh record ignored
    mcp.reply = ToolResult("Internal server error", True)
    bm.clear_statement_cache()
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)   # the failed refresh falls back on the stored copy
    bm.clear_statement_cache()
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 4                       # marker ignored too


@pytest.mark.unit
def test_refresh_still_lets_the_parallel_tools_share_one_call(mcp, clock, monkeypatch):
    monkeypatch.setenv("BORSA_MCP_REFRESH", "1")
    mcp.reply = ToolResult(ALL3, False)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    bm.get_income_statement("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1


@pytest.mark.unit
@pytest.mark.parametrize("content", ["not json{", "[]", '{"key": 1}', "", '{"fetched_at": "garbage"}',
                                      '{"fetched_at": "2026-12-09T12:00:00+00:00", "content": "oops"}',
                                      '{"fetched_at": "2026-12-09T12:00:00+00:00", "content": {"balance": "x"}}'])
def test_a_damaged_cache_file_is_ignored(mcp, clock, content):
    path = borsa_cache.cache_dir() / "statements_KCHOL_q.json"
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    mcp.reply = ToolResult(ALL3, False)
    assert "TOPLAM VARLIKLAR" in bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["source"] == "borsapy"   # and it was repaired


@pytest.mark.unit
def test_writes_are_atomic_and_leave_no_temp_files(clock, monkeypatch):
    borsa_cache.write("k", {"content": "one"})
    assert [p.name for p in borsa_cache.cache_dir().iterdir()] == ["k.json"]
    real_replace = os.replace

    def broken(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    borsa_cache.write("k", {"content": "two"})           # must not raise
    monkeypatch.setattr(os, "replace", real_replace)
    assert borsa_cache.read("k")["content"] == "one"       # the old file is intact
    assert [p.name for p in borsa_cache.cache_dir().iterdir()] == ["k.json"]   # no .tmp left behind


@pytest.mark.unit
def test_an_unwritable_cache_directory_does_not_break_a_run(mcp, clock, monkeypatch):
    blocker = borsa_cache.cache_dir().parent / "blocker"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("a file where the directory should be")
    monkeypatch.setenv("BORSA_MCP_CACHE_DIR", str(blocker / "sub"))
    mcp.reply = ToolResult(ALL3, False)
    assert "TOPLAM VARLIKLAR" in bm.get_balance_sheet("KCHOL.IS", "quarterly", None)


# ------------------------------------------------- ratios, profile, news

def _fund_reply(calls):
    out = []
    for tool, args in calls:
        if tool == "get_profile":
            out.append(ToolResult(META.replace("borsapy", "yfinance") + "## profile\nsymbol: KCHOL\nname: KCHOL\nsector: MALİ KURULUŞLAR\nmarket_cap: 461026300000\n", False))
        elif tool == "get_financial_ratios":
            out.append(ToolResult(META.replace("borsapy", "isyatirim") + "symbol: KCHOL\ncurrent_price: 181.8\n## valuation\npe_ratio: 7.1\n", False))
        elif tool == "get_quote":
            out.append(ToolResult(META.replace("borsapy", "yfinance") + "## data\nsymbol: KCHOL\ncurrent_price: 181.8\n", False))
        else:
            out.append(ToolResult(META.replace("borsapy", "kap") + "## matches\n```tsv\nsymbol\tname\tmarket\tasset_type\texchange\nKCHOL\tKOÇ HOLDİNG A.Ş.\tbist\tstock\tBIST\n```\n", False))
    return out


@pytest.mark.unit
def test_profile_and_ratios_are_cached_a_day_but_the_quote_is_always_live(mcp, clock):
    mcp.reply = _fund_reply
    names = lambda: [t for c in mcp.calls for t, _ in c]   # noqa: E731  (the four tools go out as four calls)
    first = bm.get_fundamentals("KCHOL.IS", None)
    assert sorted(names()) == sorted(["get_profile", "get_financial_ratios", "get_quote", "search_symbol"])
    assert "önbellek" not in first.splitlines()[0]
    clock["advance"](hours=23)
    second = bm.get_fundamentals("KCHOL.IS", None)
    assert names()[4:] == ["get_quote"]
    assert "önbellek 2026-12-09" in second.splitlines()[0] and "Price: 181.8 TRY" in second
    clock["advance"](hours=2)
    bm.get_fundamentals("KCHOL.IS", None)
    assert len(names()) == 9


@pytest.mark.unit
def test_news_is_cached_for_thirty_minutes_and_errors_are_not(mcp, clock):
    day = "03 Dec 2026 10:00"
    mcp.reply = ToolResult("Internal server error", True)
    with pytest.raises(VendorUnavailableError):
        bm.NEWS_RETRY_DELAY = 0
        bm.get_news("KCHOL.IS", "2026-12-01", "2026-12-08")
    news_calls = lambda: len([c for c in mcp.calls if c[0][0] == "get_news"])   # noqa: E731  (the name lookup is not counted)
    n_failed = news_calls()
    mcp.reply = ToolResult(_news([(1, "Genel Kurul", day)]), False)
    first = bm.get_news("KCHOL.IS", "2026-12-01", "2026-12-08")
    assert "Genel Kurul" in first and news_calls() == n_failed + 1
    clock["advance"](minutes=29)
    second = bm.get_news("KCHOL.IS", "2026-12-01", "2026-12-08")
    assert news_calls() == n_failed + 1 and "önbellek 2026-12-09" in second.splitlines()[0]
    clock["advance"](minutes=2)
    bm.get_news("KCHOL.IS", "2026-12-01", "2026-12-08")
    assert news_calls() == n_failed + 2


@pytest.mark.unit
def test_prices_are_never_cached(mcp, clock):
    prices = META + "symbol: KCHOL\n## data\n```tsv\ndate\topen\thigh\tlow\tclose\tvolume\n2026-12-01T00:00:00\t1\t2\t0.5\t1.5\t10\n```\n"
    mcp.reply = ToolResult(prices, False)
    bm.get_stock_data("KCHOL.IS", "2026-12-01", "2026-12-03")
    bm.get_stock_data("KCHOL.IS", "2026-12-01", "2026-12-03")
    assert len(mcp.calls) == 2 and _stmt_files() == []


@pytest.mark.unit
def test_prices_from_the_servers_fallback_are_marked(mcp):
    prices = META.replace("borsapy", "yfinance") + "symbol: KCHOL\n## data\n```tsv\ndate\topen\thigh\tlow\tclose\tvolume\n2026-12-01T00:00:00\t1\t2\t0.5\t1.5\t10\n```\n"
    mcp.reply = ToolResult(prices, False)
    assert "kaynak: Borsa MCP (yfinance yedeği) |" in bm.get_stock_data("KCHOL.IS", "2026-12-01", "2026-12-03")


# --------------------------------------------------------------- switches

@pytest.mark.unit
def test_disabled_switch_makes_no_network_call_and_reads_no_cache(mcp, clock, monkeypatch):
    mcp.reply = ToolResult(ALL3, False)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    calls_before = len(mcp.calls)
    monkeypatch.setenv("BORSA_MCP_DISABLED", "1")
    bm.clear_statement_cache()
    for fn, args in [(bm.get_balance_sheet, ("KCHOL.IS", "quarterly", None)),
                     (bm.get_fundamentals, ("KCHOL.IS", None)),
                     (bm.get_news, ("KCHOL.IS", "2026-12-01", "2026-12-08")),
                     (bm.get_stock_data, ("KCHOL.IS", "2026-12-01", "2026-12-08"))]:
        with pytest.raises(VendorNotConfiguredError, match="BORSA_MCP_DISABLED"):
            fn(*args)
    assert len(mcp.calls) == calls_before


@pytest.mark.unit
def test_disabled_switch_stops_the_real_transport_before_any_session(monkeypatch):
    monkeypatch.setenv("BORSA_MCP_URL", "http://borsa-mcp.invalid:8000/mcp/")
    monkeypatch.setenv("BORSA_MCP_DISABLED", "true")

    async def boom(url, calls):
        raise AssertionError("a session was opened")

    monkeypatch.setattr(bm, "_session_calls", boom)
    with pytest.raises(VendorNotConfiguredError):
        bm.call_tools([("get_quote", {})])


@pytest.mark.unit
def test_statement_allowance_is_180_seconds(mcp, monkeypatch):
    seen = {}

    def fake(calls, timeout=None):
        seen["timeout"] = timeout
        return [ToolResult(ALL3, False)]

    monkeypatch.setattr(bm, "call_tools", fake)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert seen["timeout"] == 180.0 == bm.STATEMENT_TIMEOUT_SECONDS


# ------------------------------------------- session errors (ExceptionGroup)

@pytest.mark.unit
def test_an_exception_group_is_unwrapped_to_its_real_cause(monkeypatch):
    monkeypatch.setenv("BORSA_MCP_URL", "http://borsa-mcp.invalid:8000/mcp/")

    class ConnectTimeout(Exception):
        pass

    async def session(url, calls):
        raise ExceptionGroup("unhandled errors in a TaskGroup", [ConnectTimeout("connect timed out")])

    monkeypatch.setattr(bm, "_session_calls", session)
    with pytest.raises(VendorUnavailableError) as exc:
        bm.call_tools([("get_quote", {})])
    assert "ExceptionGroup" not in str(exc.value) and "ConnectTimeout" in str(exc.value)

    async def refused(url, calls):
        raise ExceptionGroup("x", [ExceptionGroup("y", [ConnectionRefusedError("refused")])])

    monkeypatch.setattr(bm, "_session_calls", refused)
    with pytest.raises(VendorUnavailableError, match="ConnectionRefusedError"):
        bm.call_tools([("get_quote", {})])


@pytest.mark.unit
def test_a_timeout_does_not_poison_the_next_call(monkeypatch):
    monkeypatch.setenv("BORSA_MCP_URL", "http://borsa-mcp.invalid:8000/mcp/")
    monkeypatch.setattr(bm, "TIMEOUT_SECONDS", 0.2)
    state = {"n": 0}

    async def session(url, calls):
        state["n"] += 1
        if state["n"] == 1:
            await asyncio.sleep(30)
        return [ToolResult("ok", False)]

    monkeypatch.setattr(bm, "_session_calls", session)
    with pytest.raises(VendorUnavailableError, match="timed out"):
        bm.call_tools([("get_quote", {})])
    assert bm.call_tools([("get_quote", {})]) == [ToolResult("ok", False)]


# ------------------------------------------------------ coverage table

def _row(rows, item):
    return next(r for r in rows if r["item"] == item)


@pytest.mark.unit
def test_source_detail_reads_the_header_note():
    assert coverage.source_detail("# Balance Sheet data for X | kaynak: Borsa MCP (isyatirim) | para birimi: TRY\n") == "Borsa MCP (isyatirim)"
    assert coverage.source_detail("# News for X | kaynak: Borsa MCP (mynet, önbellek 2026-12-09) | pencere: a..b\n") == "Borsa MCP (mynet, önbellek 2026-12-09)"
    assert coverage.source_detail("## 2026-12-01 header only\nrows") is None
    assert coverage.source_detail(None) is None


@pytest.mark.unit
def test_coverage_table_shows_the_four_source_forms():
    coverage.reset()
    coverage.record("get_balance_sheet", "borsa_mcp", coverage.ARRIVED, [("borsa_mcp", "geldi")], "Borsa MCP (isyatirim)")
    coverage.record("get_income_statement", "borsa_mcp", coverage.ARRIVED, [("borsa_mcp", "geldi")], "Borsa MCP (isyatirim, önbellek 2026-12-09)")
    coverage.record("get_cashflow", "borsa_mcp", coverage.ARRIVED, [("borsa_mcp", "geldi")], "Borsa MCP (yfinance yedeği)")
    coverage.record("get_news", "yfinance", coverage.ARRIVED, [("borsa_mcp", "ulaşılamadı"), ("yfinance", "geldi")], None)
    rows = coverage.summary()
    assert (_row(rows, "Bilanço")["source"], _row(rows, "Bilanço")["status"]) == ("Borsa MCP (isyatirim)", "geldi")
    assert _row(rows, "Gelir tablosu")["source"] == "Borsa MCP (isyatirim, önbellek 2026-12-09)"
    assert _row(rows, "Gelir tablosu")["status"] == "geldi"
    assert (_row(rows, "Nakit akışı")["source"], _row(rows, "Nakit akışı")["status"]) == ("Borsa MCP (yfinance yedeği)", "geldi (yedek kaynak)")
    assert (_row(rows, "Şirket haberleri")["source"], _row(rows, "Şirket haberleri")["status"]) == ("Yahoo", "geldi")
    md = coverage.as_markdown(rows)
    assert "| Nakit akışı | Borsa MCP (yfinance yedeği) | geldi (yedek kaynak) |" in md
    coverage.reset()


@pytest.mark.unit
def test_router_passes_the_answers_source_to_the_coverage_table(monkeypatch):
    from tradingagents.dataflows import router

    coverage.reset()
    answer = "# Balance Sheet data for KCHOL.IS (quarterly) | kaynak: Borsa MCP (isyatirim, önbellek 2026-12-09) | para birimi: TRY\nItem,2026Q3\n"
    monkeypatch.setitem(router.VENDOR_METHODS["get_balance_sheet"], "borsa_mcp", lambda *a, **k: answer)
    monkeypatch.setattr(router, "get_vendor", lambda category, method=None: "borsa_mcp")
    assert router.route_to_vendor("get_balance_sheet", "KCHOL.IS", "quarterly", None) == answer
    assert _row(coverage.summary(), "Bilanço")["source"] == "Borsa MCP (isyatirim, önbellek 2026-12-09)"
    coverage.reset()


@pytest.mark.unit
def test_html_report_marks_backup_and_missing_rows(tmp_path):
    from tradingagents.reporting import write_report_tree

    state = {"trade_date": "2026-12-09", "market_report": "m", "data_coverage": [
        {"item": "Bilanço", "source": "Borsa MCP (isyatirim)", "status": "geldi"},
        {"item": "Nakit akışı", "source": "Borsa MCP (yfinance yedeği)", "status": "geldi (yedek kaynak)"},
        {"item": "Makro göstergeler", "source": "FRED", "status": "ulaşılamadı"}]}
    write_report_tree(state, "KCHOL.IS", tmp_path)
    page = (tmp_path / "complete_report.html").read_text(encoding="utf-8")
    assert page.count('class="cov-backup"') == 1 and page.count('class="cov-missing"') == 1
    assert "<tr><td>Bilanço</td>" in page
