"""Borsa MCP vendor: BIST-only routing, parsing of the server's text format, and the
point-in-time guards. The MCP client is mocked; nothing here reaches a network."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from tradingagents.dataflows import router
from tradingagents.dataflows.config import get_config, set_config
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors import borsa_mcp as bm
from tradingagents.dataflows.vendors.borsa_mcp import ToolResult

META = "## metadata\nmarket: bist\nsymbols: KCHOL\nsource: borsapy\nsuccessful_count: 1\nfailed_count: 0\n"

BALANCE = META + (
    "symbol: KCHOL\nstatement_type: balance\nperiod: quarterly\ncurrency: TRY\n"
    "```tsv\nKalem\t2026Q3\t2026Q2\n"
    "  Nakit ve Nakit Benzerleri\t453270000000\t436086000000\n"
    "  Stoklar\t0\t0\n"
    "TOPLAM VARLIKLAR\t6736183000000\t6233515000000\n```\n"
)
INCOME = META + (
    "symbol: KCHOL\nstatement_type: income\nperiod: quarterly\ncurrency: TRY\n"
    "```tsv\nKalem\t2026Q3\t2026Q2\n"
    "Satış Gelirleri\t2002352000000\t1180496000000\n"
    "Hisse Başına Kazanç\t2\t1\n```\n"
)


def _news(rows):
    body = "".join(f"{i}\t{t}\t{t}\tKAP\thttps://x/{i}\t{d}\t[\"KCHOL\"]\n" for i, t, d in rows)
    return META + "symbol: KCHOL\n## news\n```tsv\nid\ttitle\tsummary\tsource\turl\tpublished_date\tsymbols\n" + body + "```\n"


def _prices(n=3):
    rows = "".join(f"2026-12-0{i + 1}T00:00:00\t10{i}\t11{i}\t9{i}\t10{i}.5\t1000{i}\n" for i in range(n))
    return META + "symbol: KCHOL\n## data\n```tsv\ndate\topen\thigh\tlow\tclose\tvolume\n" + rows + "```\ndata_points: 3\n"


REAL_SECTOR_OF, REAL_FX_CONTEXT, REAL_MACRO_CONTEXT = bm._sector_of, bm._fx_context, bm._macro_context_lines


@pytest.fixture(autouse=True)
def _fresh_statement_cache(monkeypatch):
    bm.clear_statement_cache()
    # The fixtures' 2026 periods must not age into "stale" as the calendar moves on.
    monkeypatch.setattr(bm, "STATEMENT_MAX_AGE_DAYS", 10**6)
    # Sector lookup and exchange-rate context are separate Borsa MCP calls with their own tests;
    # here they would only add calls to the ones these tests count.
    monkeypatch.setattr(bm, "_sector_of", lambda code: None)
    monkeypatch.setattr(bm, "_fx_context", lambda: [])
    monkeypatch.setattr(bm, "_macro_context_lines", lambda: [])
    yield
    bm.clear_statement_cache()


@pytest.fixture
def mcp(monkeypatch):
    """Replace the MCP session with a recorder; ``mcp.reply`` supplies the results."""
    state = type("S", (), {"calls": [], "timeouts": [], "reply": None, "detail_calls": [],
                           "detail": ToolResult("error: no detail mocked", True)})()

    def fake(calls, timeout=None):
        if all(t == "get_news" and "news_id" in a for t, a in calls):   # KAP detail pages: counted apart
            state.detail_calls.extend(a["news_id"] for _, a in calls)
            d = state.detail(calls) if callable(state.detail) else state.detail
            return d if isinstance(d, list) else [d] * len(calls)
        state.calls.append(calls)
        state.timeouts.append(timeout)
        out = state.reply(calls) if callable(state.reply) else state.reply
        if isinstance(out, list) and len(out) != len(calls):
            # get_fundamentals asks its four tools as four separate calls (so one failing does not
            # take the others down); a list reply is then ordered profile, ratios, quote, search.
            order = ["get_profile", "get_financial_ratios", "get_quote", "search_symbol"]
            if len(calls) == 1 and calls[0][0] in order and len(out) == len(order):
                return [out[order.index(calls[0][0])]]
        return out if isinstance(out, list) else [out] * len(calls)

    monkeypatch.setattr(bm, "call_tools", fake)
    return state


# ---------------------------------------------------------------- symbols

@pytest.mark.unit
@pytest.mark.parametrize("fn,args", [
    (bm.get_stock_data, ("NVDA", "2026-01-01", "2026-01-05")),
    (bm.get_news, ("AAPL", "2026-01-01", "2026-01-05")),
    (bm.get_balance_sheet, ("NVDA", "quarterly", None)),
    (bm.get_fundamentals, ("KCHOL", None)),  # no suffix: Yahoo-style handling decides, not this vendor
])
def test_non_bist_symbols_raise_no_market_data(fn, args, mcp):
    with pytest.raises(NoMarketDataError) as exc:
        fn(*args)
    assert "yalnız BIST (.IS)" in str(exc.value)
    assert mcp.calls == []


@pytest.mark.unit
def test_symbol_loses_its_suffix_and_goes_out_as_bist(mcp):
    mcp.reply = ToolResult(BALANCE, False)
    bm.get_balance_sheet("kchol.is", "quarterly", None)
    (tool, args), = mcp.calls[0]
    assert tool == "get_financial_statements"
    assert args == {"symbol": "KCHOL", "market": "bist", "period": "quarterly",
                    "statement_type": "all", "last_n": 8}


@pytest.mark.unit
def test_annual_period_sends_no_last_n(mcp):
    mcp.reply = ToolResult(BALANCE, False)
    bm.get_balance_sheet("KCHOL.IS", "annual", None)
    assert "last_n" not in mcp.calls[0][0][1] and mcp.calls[0][0][1]["period"] == "annual"


# ----------------------------------------------------------------- config

@pytest.mark.unit
def test_missing_url_is_not_configured(monkeypatch):
    monkeypatch.delenv("BORSA_MCP_URL", raising=False)
    with pytest.raises(VendorNotConfiguredError):
        bm.get_stock_data("KCHOL.IS", "2026-12-01", "2026-12-08")


@pytest.mark.unit
def test_timeout_is_vendor_unavailable(monkeypatch):
    monkeypatch.setenv("BORSA_MCP_URL", "http://borsa-mcp.invalid:8000/mcp/")
    monkeypatch.setattr(bm, "TIMEOUT_SECONDS", 0.2)

    async def hang(url, calls):
        await asyncio.sleep(30)

    monkeypatch.setattr(bm, "_session_calls", hang)
    with pytest.raises(VendorUnavailableError):
        bm.get_stock_data("KCHOL.IS", "2026-12-01", "2026-12-08")


@pytest.mark.unit
def test_connection_failure_is_vendor_unavailable(monkeypatch):
    monkeypatch.setenv("BORSA_MCP_URL", "http://borsa-mcp.invalid:8000/mcp/")

    async def refuse(url, calls):
        raise ConnectionRefusedError("boom")

    monkeypatch.setattr(bm, "_session_calls", refuse)
    with pytest.raises(VendorUnavailableError):
        bm.get_stock_data("KCHOL.IS", "2026-12-01", "2026-12-08")


# ------------------------------------------------------------- statements

@pytest.mark.unit
def test_statement_is_csv_in_million_try_with_header(mcp):
    mcp.reply = ToolResult(INCOME, False)
    out = bm.get_income_statement("KCHOL.IS", "quarterly", None)
    head = out.splitlines()[0]
    assert head == ("# Income Statement data for KCHOL.IS (quarterly) | kaynak: Borsa MCP (isyatirim) | "
                    "para birimi: TRY")
    assert "KÜMÜLATİF" in out and "TMS 29" in out
    assert "Item,2026Q3,2026Q2" in out
    assert "Satış Gelirleri,2002352,1180496" in out
    assert "Hisse Başına Kazanç,2,1" in out  # per-share rows are not rescaled


@pytest.mark.unit
def test_all_zero_rows_are_dropped(mcp):
    mcp.reply = ToolResult(BALANCE, False)
    out = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert "Stoklar" not in out and "TOPLAM VARLIKLAR,6736183,6233515" in out


@pytest.mark.unit
def test_historical_run_withholds_undated_statements(mcp):
    out = bm.get_balance_sheet("KCHOL.IS", "quarterly", "2024-03-01")
    assert "withheld for this date" in out and mcp.calls == []


@pytest.mark.unit
def test_historical_run_withholds_live_profile(mcp):
    out = bm.get_fundamentals("KCHOL.IS", "2024-03-01")
    assert "withheld for this date" in out and mcp.calls == []


@pytest.mark.unit
def test_empty_statement_is_no_market_data(mcp):
    mcp.reply = ToolResult(META, False)  # what an unknown symbol gets: no table
    with pytest.raises(NoMarketDataError):
        bm.get_balance_sheet("XXXXQQ.IS", "quarterly", None)


@pytest.mark.unit
def test_server_error_text_about_symbol_is_no_data_other_errors_are_unavailable(mcp):
    mcp.reply = ToolResult("Historical data fetch failed: TradingView error: invalid symbol", True)
    with pytest.raises(NoMarketDataError):
        bm.get_stock_data("XXXXQQ.IS", "2026-12-01", "2026-12-08")
    mcp.reply = ToolResult("Internal server error", True)
    with pytest.raises(VendorUnavailableError):
        bm.get_stock_data("KCHOL.IS", "2026-12-01", "2026-12-08")


# ------------------------------------------------------------ fundamentals

@pytest.mark.unit
def test_fundamentals_combines_profile_ratios_quote_and_name(mcp):
    profile = META + "## profile\nsymbol: KCHOL\nname: KCHOL\nsector: MALİ KURULUŞLAR\nmarket_cap: 461026300000\npe_ratio: 7.1\n"
    ratios = META + "symbol: KCHOL\ncurrent_price: 181.8\n## valuation\npe_ratio: 7.1\npb_ratio: 0.5\nev_sales: 1.75\n"
    quote = META + "## data\nsymbol: KCHOL\ncurrent_price: 181.8\nvolume: 21447194\n"
    search = META + "## matches\n```tsv\nsymbol\tname\tmarket\tasset_type\texchange\nKOCFN\tKOÇ FİNANSMAN A.Ş.\tbist\tstock\tBIST\nKCHOL\tKOÇ HOLDİNG A.Ş.\tbist\tstock\tBIST\n```\n"
    mcp.reply = [ToolResult(profile, False), ToolResult(ratios, False), ToolResult(quote, False), ToolResult(search, False)]
    out = bm.get_fundamentals("KCHOL.IS", None)
    assert out.startswith("# Company Fundamentals for KCHOL.IS | kaynak: Borsa MCP (borsapy) | para birimi: TRY")
    assert "Name: KOÇ HOLDİNG A.Ş." in out and "Price to Book: 0.5" in out and "Price: 181.8 TRY" in out
    assert "TMS 29" in out


# -------------------------------------------------------------------- news

def _fmt(dt):
    return dt.strftime("%d %b %Y %H:%M")


@pytest.mark.unit
def test_news_is_filtered_to_the_window(mcp):
    now = datetime.now(UTC) + timedelta(hours=3)
    inside, outside = now - timedelta(days=1), now - timedelta(days=20)
    mcp.reply = ToolResult(_news([("a", "***KCHOL*** Inside Disclosure", _fmt(inside)),
                                  ("b", "***KCHOL*** Old Disclosure", _fmt(outside))]), False)
    start = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    out = bm.get_news("KCHOL.IS", start, now.strftime("%Y-%m-%d"))
    assert "Inside Disclosure" in out and "Old Disclosure" not in out and "***" not in out
    assert out.splitlines()[0].startswith("# News for KCHOL.IS | kaynak: Borsa MCP")


@pytest.mark.unit
def test_news_window_before_the_feed_reaches_is_a_gap_not_an_absence(mcp):
    mcp.reply = ToolResult(_news([("a", "***KCHOL*** Recent", "07 Dec 2026 08:30")]), False)
    out = bm.get_news("KCHOL.IS", "2024-01-01", "2024-01-10")
    assert "unavailable" in out and "Recent" not in out


@pytest.mark.unit
def test_news_drops_future_disclosures_in_a_backtest(mcp):
    mcp.reply = ToolResult(_news([("a", "***KCHOL*** Before", "02 Dec 2026 09:00"),
                                  ("b", "***KCHOL*** After", "07 Dec 2026 08:30")]), False)
    out = bm.get_news("KCHOL.IS", "2026-11-25", "2026-12-03")
    assert "Before" in out and "After" not in out


@pytest.mark.unit
def test_kap_time_is_turkey_local_and_reported_in_utc(mcp):
    assert bm._parse_kap_date("07 Dec 2026 08:30") == datetime(2026, 12, 7, 5, 30, tzinfo=UTC)
    assert bm._parse_kap_date("garbage") is None


@pytest.mark.unit
def test_bulk_ticker_titles_are_collapsed():
    title = "***" + " ** ".join(f"T{i}" for i in range(30)) + "*** MERKEZİ KAYIT (Duyuru)"
    assert bm._clean_title(title) == "(çoklu sembol bildirimi) MERKEZİ KAYIT (Duyuru)"


@pytest.mark.unit
def test_news_error_line_is_no_market_data(mcp):
    mcp.reply = ToolResult(META + "symbol: XXXXQQ\nerror: Mynet Finans page for the specified ticker could not be found.\n", False)
    with pytest.raises(NoMarketDataError):
        bm.get_news("XXXXQQ.IS", "2026-12-01", "2026-12-08")


# ------------------------------------------------------------------ prices

@pytest.mark.unit
def test_stock_data_is_yahoo_shaped_csv(mcp):
    mcp.reply = ToolResult(_prices(), False)
    out = bm.get_stock_data("KCHOL.IS", "2026-12-01", "2026-12-03")
    lines = out.splitlines()
    assert lines[0] == ("# Stock data for KCHOL.IS from 2026-12-01 to 2026-12-03 | kaynak: Borsa MCP (borsapy) | "
                        "para birimi: TRY | düzeltilmiş fiyatlar")
    assert lines[1] == "# Total records: 3"
    assert "Date,Open,High,Low,Close,Volume" in lines and "2026-12-01,100,110,90,100.5,10000" in lines
    (tool, args), = mcp.calls[0]
    assert tool == "get_historical_data" and args["adjust"] is True and args["symbol"] == "KCHOL"


# ------------------------------------------------------------------ router

def _chain(monkeypatch, **methods):
    saved = dict(get_config()["data_vendors"])
    set_config({"data_vendors": {**saved, "core_stock_apis": "borsa_mcp,yfinance",
                                 "news_data": "borsa_mcp,yfinance",
                                 "fundamental_data": "borsa_mcp,sec_edgar,yfinance"}})
    return saved


@pytest.mark.unit
def test_router_falls_back_to_yahoo_when_borsa_mcp_is_down(monkeypatch):
    saved = _chain(monkeypatch)

    def down(*a, **k):
        raise VendorUnavailableError("borsa-mcp down")

    try:
        with patch.dict(router.VENDOR_METHODS, {"get_stock_data": {"borsa_mcp": down, "yfinance": lambda *a, **k: "YAHOO PRICES"}}):
            assert router.route_to_vendor("get_stock_data", "KCHOL.IS", "2026-12-01", "2026-12-08") == "YAHOO PRICES"
    finally:
        set_config({"data_vendors": saved})


@pytest.mark.unit
def test_router_us_symbol_skips_borsa_mcp_without_a_call(monkeypatch, mcp):
    saved = _chain(monkeypatch)
    try:
        with patch.dict(router.VENDOR_METHODS["get_stock_data"], {"yfinance": lambda *a, **k: "YAHOO NVDA"}):
            assert router.route_to_vendor("get_stock_data", "NVDA", "2026-12-01", "2026-12-08") == "YAHOO NVDA"
    finally:
        set_config({"data_vendors": saved})
    assert mcp.calls == []


@pytest.mark.unit
def test_router_without_url_still_serves_from_yahoo(monkeypatch):
    monkeypatch.delenv("BORSA_MCP_URL", raising=False)
    saved = _chain(monkeypatch)
    try:
        with patch.dict(router.VENDOR_METHODS["get_news"], {"yfinance": lambda *a, **k: "YAHOO NEWS"}):
            assert router.route_to_vendor("get_news", "KCHOL.IS", "2026-12-01", "2026-12-08") == "YAHOO NEWS"
    finally:
        set_config({"data_vendors": saved})


@pytest.mark.unit
def test_global_news_and_insider_tools_still_reach_yahoo():
    # borsa_mcp has no implementation of these, so the configured chain must not list it as the only vendor.
    for method in ("get_global_news", "get_insider_transactions"):
        assert "borsa_mcp" not in router.VENDOR_METHODS[method]
        assert "yfinance" in router.VENDOR_METHODS[method]


@pytest.mark.unit
def test_default_config_chains_and_benchmark():
    from tradingagents.default_config import build_default_config

    cfg = build_default_config()
    assert cfg["data_vendors"]["fundamental_data"] == "borsa_mcp,sec_edgar,yfinance"
    assert cfg["data_vendors"]["news_data"] == "borsa_mcp,yfinance"
    assert cfg["data_vendors"]["core_stock_apis"] == "borsa_mcp,yfinance"
    assert cfg["benchmark_map"][".IS"] == "XU100.IS"


# ------------------------------------------- one-row lists arrive as records, not tables

@pytest.mark.unit
def test_a_single_match_search_is_read_from_its_record(mcp):
    mcp.reply = ToolResult(META + "## matches\nsymbol: KCHOL\nname: KOÇ HOLDİNG A.Ş.\nmarket: bist\n"
                           "asset_type: stock\nexchange: BIST\ntotal_count: 1\n", False)
    assert bm.search_bist_symbol("KCHOL") == ("KCHOL", "KOÇ HOLDİNG A.Ş.")
    assert bm.search_bist_symbol("kchol") == ("KCHOL", "KOÇ HOLDİNG A.Ş.")
    mcp.reply = ToolResult(META + "total_count: 0\n", False)
    assert bm.search_bist_symbol("XXXXQQ") is None
    assert bm.search_bist_symbol("not a code!") is None


@pytest.mark.unit
def test_a_single_row_price_window_is_read_from_its_record(mcp):
    mcp.reply = ToolResult(META + "symbol: KCHOL\n## data\ndate: 2026-12-08T00:00:00\nopen: 184.6\nhigh: 185.3\n"
                           "low: 180.6\nclose: 181.8\nvolume: 21447194\ndata_points: 1\n", False)
    out = bm.get_stock_data("KCHOL.IS", "2026-12-08", "2026-12-08")
    assert "# Total records: 1" in out and "2026-12-08,184.6,185.3,180.6,181.8,21447194" in out


@pytest.mark.unit
def test_a_single_disclosure_is_read_from_its_record_with_its_own_source(mcp):
    mcp.reply = ToolResult(META.replace("borsapy", "mynet") + "symbol: KCHOL\n## news\nid: a1\n"
                           "title: ***KCHOL*** Tek Bildirim\nsummary: x\nsource: KAP\nurl: https://x/a1\n"
                           "published_date: 02 Dec 2026 09:00\nsymbols: [\"KCHOL\"]\n", False)
    out = bm.get_news("KCHOL.IS", "2026-11-25", "2026-12-03")
    assert "Tek Bildirim" in out and "source: KAP" in out


@pytest.mark.unit
@pytest.mark.parametrize("text", ["07 Ara 2026 08:30", "07 Dec 2026 08:30", "07 Aralık 2026 08:30", "7 ARA 2026 08:30"])
def test_kap_dates_parse_in_turkish_or_english(text):
    assert bm._parse_kap_date(text) == datetime(2026, 12, 7, 5, 30, tzinfo=UTC)


@pytest.mark.unit
@pytest.mark.parametrize("turkish,month", [("Oca", 1), ("Şub", 2), ("Nis", 4), ("Haz", 6), ("Tem", 7), ("Ağu", 8), ("Eyl", 9), ("Eki", 10), ("Kas", 11)])
def test_every_turkish_month_abbreviation_is_known(turkish, month):
    assert bm._parse_kap_date(f"15 {turkish} 2026 10:00").month == (month if month != 0 else 1)


@pytest.mark.unit
def test_statements_get_a_longer_allowance_than_other_calls(monkeypatch):
    seen = []
    monkeypatch.setattr(bm, "call_tools", lambda calls, timeout=None: seen.append(timeout) or [ToolResult(BALANCE, False)])
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert seen == [bm.STATEMENT_TIMEOUT_SECONDS] and bm.STATEMENT_TIMEOUT_SECONDS > bm.TIMEOUT_SECONDS


@pytest.mark.unit
def test_news_upstream_error_is_retried_once_then_unavailable(mcp, monkeypatch):
    monkeypatch.setattr(bm, "NEWS_RETRY_DELAY", 0)
    mcp.reply = ToolResult(META + "symbol: KCHOL\nerror: Server disconnected without sending a response.\n", False)
    with pytest.raises(VendorUnavailableError):
        bm.get_news("KCHOL.IS", "2026-12-01", "2026-12-08")
    assert len(mcp.calls) == 2


@pytest.mark.unit
def test_news_recovers_when_the_retry_succeeds(mcp, monkeypatch):
    monkeypatch.setattr(bm, "NEWS_RETRY_DELAY", 0)
    bad = ToolResult(META + "symbol: KCHOL\nerror: Server disconnected\n", False)
    good = ToolResult(_news([("a", "***KCHOL*** Ok", "02 Dec 2026 09:00")]), False)
    answers = iter([bad, good])
    mcp.reply = lambda calls: ToolResult("error: no name", True) if calls[0][0] == "search_symbol" else next(answers)
    assert "Ok" in bm.get_news("KCHOL.IS", "2026-11-25", "2026-12-03")


@pytest.mark.unit
def test_three_statements_share_one_borsa_mcp_call(mcp):
    all_three = BALANCE + INCOME.replace(META, "")
    mcp.reply = ToolResult(all_three, False)
    bs = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    inc = bm.get_income_statement("KCHOL.IS", "quarterly", None)
    assert "TOPLAM VARLIKLAR" in bs and "Satış Gelirleri" in inc
    assert len(mcp.calls) == 1            # one upstream call served both
    with pytest.raises(NoMarketDataError):  # cash flow was not in the answer
        bm.get_cashflow("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1
    bm.get_balance_sheet("KCHOL.IS", "annual", None)   # another period is another call
    assert len(mcp.calls) == 2


@pytest.mark.unit
def test_concurrent_statement_tools_trigger_a_single_fetch(monkeypatch):
    import threading
    import time as _t

    calls = []

    def slow(calls_, timeout=None):
        calls.append(1)
        _t.sleep(0.2)
        return [ToolResult(BALANCE + INCOME.replace(META, ""), False)]

    monkeypatch.setattr(bm, "call_tools", slow)
    threads = [threading.Thread(target=fn, args=("KCHOL.IS", "quarterly", None))
               for fn in (bm.get_balance_sheet, bm.get_income_statement, bm.get_balance_sheet)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1


@pytest.mark.unit
def test_a_failed_statement_fetch_is_remembered_and_not_asked_again(mcp, monkeypatch):
    mcp.reply = ToolResult("Internal server error", True)
    for _ in range(3):   # the three parallel statement tools
        with pytest.raises(VendorUnavailableError):
            bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1
    # a new run (empty memory) within 30 minutes does not go to the source either
    bm.clear_statement_cache()
    with pytest.raises(VendorUnavailableError, match="failed recently"):
        bm.get_income_statement("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1
    # ...unless the user asks for a refresh
    monkeypatch.setenv("BORSA_MCP_REFRESH", "1")
    bm.clear_statement_cache()
    mcp.reply = ToolResult(BALANCE, False)
    assert "TOPLAM VARLIKLAR" in bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 2


@pytest.mark.unit
def test_borsa_mcp_calls_run_one_at_a_time(monkeypatch):
    import threading
    import time as _t

    monkeypatch.setenv("BORSA_MCP_URL", "http://borsa-mcp.invalid:8000/mcp/")
    active, peak = [0], [0]

    async def session(url, calls):
        active[0] += 1
        peak[0] = max(peak[0], active[0])
        await asyncio.sleep(0.1)
        active[0] -= 1
        return [ToolResult("ok", False)]

    monkeypatch.setattr(bm, "_session_calls", session)
    threads = [threading.Thread(target=bm.call_tools, args=([("get_financial_ratios", {})],)) for _ in range(4)]
    started = _t.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 1 and _t.monotonic() - started >= 0.4


@pytest.mark.unit
def test_calls_that_do_not_scrape_is_yatirim_are_not_made_to_wait(monkeypatch):
    """News, prices and quotes go to other sources: they run side by side."""
    import threading

    monkeypatch.setenv("BORSA_MCP_URL", "http://borsa-mcp.invalid:8000/mcp/")
    active, peak = [0], [0]

    async def session(url, calls):
        active[0] += 1
        peak[0] = max(peak[0], active[0])
        await asyncio.sleep(0.2)
        active[0] -= 1
        return [ToolResult("ok", False)]

    monkeypatch.setattr(bm, "_session_calls", session)
    threads = [threading.Thread(target=bm.call_tools, args=([("get_news", {})],)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] > 1


@pytest.mark.unit
def test_stale_statements_are_refused_so_the_router_moves_on(mcp, monkeypatch):
    monkeypatch.setattr(bm, "STATEMENT_MAX_AGE_DAYS", 200)
    mcp.reply = ToolResult(BALANCE.replace("2026Q3", "2020Q3").replace("2026Q2", "2020Q2"), False)
    with pytest.raises(NoMarketDataError, match="stale"):
        bm.get_balance_sheet("KCHOL.IS", "quarterly", None)


@pytest.mark.unit
@pytest.mark.parametrize("label,end", [("2026Q3", (2026, 9, 30)), ("2025Q4", (2025, 12, 31)), ("2026Q1", (2026, 3, 31)),
                                        ("2025", (2025, 12, 31)), ("2024-6", (2024, 6, 30)), ("2026-09-30", (2026, 9, 30))])
def test_period_labels_map_to_period_end_dates(label, end):
    from datetime import date

    assert bm._period_end(label) == date(*end)
    assert bm._period_end("Kalem") is None


@pytest.mark.unit
def test_headers_name_the_servers_own_source(mcp):
    mcp.reply = ToolResult(BALANCE.replace("source: borsapy", "source: yfinance"), False)
    assert bm.get_balance_sheet("KCHOL.IS", "quarterly", None).startswith(
        "# Balance Sheet data for KCHOL.IS (quarterly) | kaynak: Borsa MCP (yfinance yedeği) |")
