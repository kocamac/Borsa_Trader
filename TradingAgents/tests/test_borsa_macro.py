"""Turkish macro vendor (Borsa MCP): alias mapping, point-in-time cuts, key handling, cache, routing.

Borsa MCP is mocked; the response shapes are the real ones saved in docs/borsa-mcp/ornek-yanitlar/makro_kesif.txt.
"""

from datetime import UTC, datetime

import pytest

from tests.test_borsa_mcp_vendor import META, REAL_MACRO_CONTEXT, _fresh_statement_cache, mcp  # noqa: F401
from tradingagents.dataflows import coverage, router
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors import borsa_cache, borsa_mcp as bm
from tradingagents.dataflows.vendors.borsa_mcp import ToolResult

TCMB = META.replace("source: borsapy", "source: tcmb")


def _inflation(rows):
    body = "".join(f"{d}\t{r}\t{c}\n" for d, r, c in rows)
    return TCMB + "data_type: inflation\nregion: tr\n## inflation_data\n```tsv\ndate\trate\tchange\n" + body + "```\n"


TUFE = _inflation([("2026-11-01", "30.08", "1.11"), ("2026-10-01", "29.77", "2.58"), ("2026-09-01", "29.73", "1.84"),
                   ("2026-08-01", "31.51", "1.84")])


def _fx(rows, symbol="USD"):
    body = "".join(f"{d}\t{o}\t{h}\t{lo}\t{c}\n" for d, o, h, lo, c in rows)
    return META + f"symbol: {symbol}\n## data\n```tsv\ndate\topen\thigh\tlow\tclose\n" + body + "```\ndata_points: {len(rows)}\n"


USD = _fx([("2026-12-04", 50.88, 51.16, 50.87, 50.9868), ("2026-12-07", 51.01, 51.08, 50.99, 51.0125),
           ("2026-12-08", 51.01, 51.24, 51.00, 51.0465)])
NO_KEY = ToolResult("EVDS operation failed: EVDS_API_KEY environment variable required for action='series'. "
                    "Catalog actions work without a key.", True)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": datetime(2026, 12, 9, 12, 0, tzinfo=UTC)}
    monkeypatch.setattr(borsa_cache, "now", lambda: state["now"])
    return state


# ------------------------------------------------------------------ aliases

@pytest.mark.unit
@pytest.mark.parametrize("name", ["tufe", "TUFE", "tr_cpi", "TR-CPI", " tr cpi "])
def test_cpi_aliases_map_to_tufe(mcp, name):
    mcp.reply = ToolResult(TUFE, False)
    out = bm.get_macro_data(name, "2026-12-09")
    assert mcp.calls[0][0][1]["inflation_type"] == "tufe" and "TÜFE" in out


@pytest.mark.unit
@pytest.mark.parametrize("name", ["ufe", "tr_ppi"])
def test_ppi_aliases_map_to_ufe(mcp, name):
    mcp.reply = ToolResult(TUFE, False)
    bm.get_macro_data(name, "2026-12-09")
    assert mcp.calls[0][0][1]["inflation_type"] == "ufe"


@pytest.mark.unit
@pytest.mark.parametrize("name", ["cpi", "fed_funds_rate", "CPIAUCSL", "ons-altin", "tr_cds", ""])
def test_unknown_names_fall_through_without_touching_the_network(mcp, monkeypatch, name):
    monkeypatch.delenv("BORSA_MCP_URL", raising=False)      # a US run with no Borsa MCP configured at all
    with pytest.raises(NoMarketDataError, match="not a Turkish macro alias"):
        bm.get_macro_data(name, "2026-12-09")
    assert mcp.calls == []


# --------------------------------------------------------------- inflation

@pytest.mark.unit
def test_inflation_layout_and_request(mcp):
    mcp.reply = ToolResult(TUFE, False)
    out = bm.get_macro_data("tufe", "2026-12-09", 120)
    (tool, args), = mcp.calls[0]
    assert tool == "get_macro_data" and args["data_type"] == "inflation" and args["region"] == "tr"
    assert args["end_date"] == "2026-12-09" and args["start_date"] < "2026-08-12"
    lines = out.splitlines()
    assert lines[0] == "## Borsa MCP: TÜFE (tüketici fiyatları) (tufe) | kaynak: Borsa MCP (tcmb) |"
    assert "**Latest:** yıllık 30.08%, aylık 1.11% (2026-11 dönemi)" in out
    assert "| 2026-11 | 30.08 | 1.11 |" in out and "| Date | Annual % | Monthly % |" in out
    assert "sonradan revize edilmiş olabilir" in out


@pytest.mark.unit
def test_a_month_is_not_visible_before_it_was_published(mcp):
    mcp.reply = ToolResult(TUFE, False)
    before = bm.get_macro_data("tufe", "2026-12-02")        # November's figure comes out on 3 December
    assert "2026-11" not in before and "| 2026-10 |" in before and "(2026-10 dönemi)" in before
    after = bm.get_macro_data("tufe", "2026-12-03")
    assert "(2026-11 dönemi)" in after


@pytest.mark.unit
def test_historical_run_is_cut_at_the_as_of_date(mcp):
    mcp.reply = ToolResult(TUFE, False)
    out = bm.get_macro_data("tufe", "2026-09-30", 120)
    assert "| 2026-08 |" in out and not any(f"| 2026-{m} |" in out for m in ("09", "10", "11"))


@pytest.mark.unit
def test_nothing_published_in_the_window_is_no_data(mcp):
    mcp.reply = ToolResult(TUFE, False)
    with pytest.raises(NoMarketDataError):
        bm.get_macro_data("tufe", "2025-01-15", 60)
    mcp.reply = ToolResult(TCMB, False)
    with pytest.raises(NoMarketDataError):
        bm.get_macro_data("tufe", "2026-12-09")


@pytest.mark.unit
def test_inflation_is_cached_a_day(mcp, clock):
    from datetime import timedelta

    mcp.reply = ToolResult(TUFE, False)
    bm.get_macro_data("tufe", "2026-12-09")
    out = bm.get_macro_data("tufe", "2026-12-09")
    assert len(mcp.calls) == 1 and "önbellek 2026-12-09" in out.splitlines()[0]
    clock["now"] += timedelta(hours=25)
    bm.get_macro_data("tufe", "2026-12-09")
    assert len(mcp.calls) == 2


@pytest.mark.unit
def test_context_line_has_the_latest_cpi_and_never_an_invented_policy_rate(mcp, clock, monkeypatch):
    monkeypatch.setattr(bm, "_macro_context_lines", REAL_MACRO_CONTEXT)
    mcp.reply = ToolResult(TUFE, False)
    assert bm._macro_context_lines() == ["Son TÜFE: yıllık %30.08, aylık %1.11 (2026-11 dönemi; kaynak TCMB)"]
    mcp.reply = ToolResult("Internal server error", True)
    bm.borsa_cache.write_failure  # noqa: B018 (the helper exists; nothing else is written for the context)
    assert bm._macro_context_lines() in ([], ["Son TÜFE: yıllık %30.08, aylık %1.11 (2026-11 dönemi; kaynak TCMB)"])  # cached copy may serve


@pytest.mark.unit
def test_context_line_is_empty_when_the_source_is_down(mcp, monkeypatch):
    monkeypatch.setattr(bm, "_macro_context_lines", REAL_MACRO_CONTEXT)
    mcp.reply = ToolResult("Internal server error", True)
    assert bm._macro_context_lines() == []


# ---------------------------------------------------------------------- fx

@pytest.mark.unit
@pytest.mark.parametrize("alias,symbol", [("usdtry", "USD"), ("eurtry", "EUR"), ("gram_altin", "gram-altin")])
def test_fx_aliases_use_the_right_symbols_and_never_ons_altin(mcp, alias, symbol):
    mcp.reply = ToolResult(USD, False)
    bm.get_macro_data(alias, "2026-12-09")
    (tool, args), = mcp.calls[0]
    assert tool == "get_historical_data" and args["market"] == "fx" and args["symbol"] == symbol
    assert "ons" not in args["symbol"]


@pytest.mark.unit
def test_fx_layout_and_cut(mcp):
    mcp.reply = ToolResult(USD, False)
    out = bm.get_macro_data("usdtry", "2026-12-07")
    assert out.splitlines()[0].startswith("## Borsa MCP: USD/TRY (TRY per US dollar) (usdtry) | kaynak: Borsa MCP (borsapy) |")
    assert "**Latest:** 51.0125 (2026-12-07)" in out and "2026-12-08" not in out
    assert "| 2026-12-04 | 50.9868 |" in out and "revize" not in out
    assert "(+0.05%)" in out       # 51.0125 vs 50.9868


@pytest.mark.unit
def test_fx_is_never_cached(mcp):
    mcp.reply = ToolResult(USD, False)
    bm.get_macro_data("usdtry", "2026-12-09")
    bm.get_macro_data("usdtry", "2026-12-09")
    assert len(mcp.calls) == 2


# -------------------------------------------------------------------- EVDS

@pytest.mark.unit
def test_evds_without_a_key_is_not_configured(mcp):
    mcp.reply = NO_KEY
    with pytest.raises(VendorNotConfiguredError, match="EVDS_API_KEY"):
        bm.get_macro_data("tr_funding_cost", "2026-12-09")
    (tool, args), = mcp.calls[0]
    assert tool == "get_evds_data" and args["action"] == "series" and args["series_code"] == "TP.APIFON4"


@pytest.mark.unit
def test_evds_series_codes_are_the_verified_ones():
    assert {k: v[0] for k, v in bm.TR_EVDS.items()} == {
        "tr_policy_rate": "TP.BISPOLFAIZ.TUR", "tr_funding_cost": "TP.APIFON4",
        "tr_tlref": "TP.BISTTLREF.ORAN", "tr_deposit_rate": "TP.TRY.MT06"}
    assert "tr_cds" not in bm.MACRO_ALIASES


@pytest.mark.unit
def test_evds_series_with_a_key(mcp, clock):
    # The real shape (docs/borsa-mcp/ornek-yanitlar/evds_seri_yanit.txt): ## gozlemler, tarih/deger.
    table = (META.replace("borsapy", "tcmb_evds") + "action: series\nseri_kodu: TP.APIFON4\n## gozlemler\n```tsv\n"
             "tarih\tdeger\n2026-12-04\t39\n2026-12-07\t39\n2026-12-08\t39.5\n2026-12-10\t99\n```\ntoplam_gozlem: 4\n")
    mcp.reply = ToolResult(table, False)
    out = bm.get_macro_data("tr_funding_cost", "2026-12-09")
    assert "**Latest:** 39.5 (2026-12-08)" in out and "2026-12-10" not in out
    assert mcp.timeouts[-1] == bm.EVDS_TIMEOUT_SECONDS                   # the cold first call needs more than 30 s
    assert "politika faizinin kendisi değildir" in out and "EVDS series: TP.APIFON4" in out
    bm.get_macro_data("tr_funding_cost", "2026-12-09")
    assert len(mcp.calls) == 1                                    # EVDS answers are kept 6 hours


@pytest.mark.unit
def test_evds_unknown_layout_is_reported_not_guessed(mcp):
    mcp.reply = ToolResult(META + "```tsv\nfoo\tbar\tbaz\n1\t2\t3\n```\n", False)
    with pytest.raises(NoMarketDataError, match="not guessed"):
        bm.get_macro_data("tr_tlref", "2026-12-09")


# ------------------------------------------------------------ switches, routing

@pytest.mark.unit
def test_disabled_switch_stops_macro_calls(mcp, monkeypatch):
    monkeypatch.setenv("BORSA_MCP_DISABLED", "1")
    with pytest.raises(VendorNotConfiguredError):
        bm.get_macro_data("tufe", "2026-12-09")
    assert mcp.calls == []


@pytest.mark.unit
def test_an_outage_is_unavailable_not_no_data(monkeypatch):
    def down(calls, timeout=None):
        raise VendorUnavailableError("down")

    monkeypatch.setattr(bm, "call_tools", down)
    with pytest.raises(VendorUnavailableError):
        bm.get_macro_data("usdtry", "2026-12-09")


@pytest.mark.unit
def test_router_serves_turkish_aliases_from_borsa_mcp_and_the_rest_from_fred(mcp, monkeypatch):
    monkeypatch.setattr(router, "get_vendor", lambda category, method=None: "borsa_mcp,fred")
    monkeypatch.setitem(router.VENDOR_METHODS["get_macro_indicators"], "fred", lambda *a, **k: "## FRED: CPI\n")
    mcp.reply = ToolResult(TUFE, False)
    coverage.reset()
    assert router.route_to_vendor("get_macro_indicators", "tufe", "2026-12-09", None).startswith("## Borsa MCP: TÜFE")
    row = next(r for r in coverage.summary() if r["item"] == "Makro göstergeler")
    assert row["source"] == "Borsa MCP (tcmb)" and row["status"] == "geldi"
    coverage.reset()
    assert router.route_to_vendor("get_macro_indicators", "cpi", "2026-12-09", None) == "## FRED: CPI\n"
    assert len(mcp.calls) == 1            # 'cpi' never reached Borsa MCP


@pytest.mark.unit
def test_router_falls_back_to_fred_when_borsa_mcp_is_down(monkeypatch):
    def down(calls, timeout=None):
        raise VendorUnavailableError("down")

    monkeypatch.setattr(bm, "call_tools", down)
    monkeypatch.setattr(router, "get_vendor", lambda category, method=None: "borsa_mcp,fred")
    monkeypatch.setitem(router.VENDOR_METHODS["get_macro_indicators"], "fred", lambda *a, **k: "## FRED: x\n")
    assert router.route_to_vendor("get_macro_indicators", "usdtry", "2026-12-09", None) == "## FRED: x\n"


@pytest.mark.unit
def test_default_chain_and_tool_description():
    from tradingagents.agents.tools import get_macro_indicators
    from tradingagents.default_config import DEFAULT_CONFIG

    assert DEFAULT_CONFIG["data_vendors"]["macro_data"] == "borsa_mcp,fred"
    text = str(get_macro_indicators.args["indicator"]) + (get_macro_indicators.description or "")
    assert "tufe" in text and "usdtry" in text and "tr_funding_cost" in text
    assert "fed_funds_rate" in text and "CPIAUCSL" in text                       # the FRED list is untouched


# ------------------------------------------------- policy rate, monthly series, coverage

POLICY = (META.replace("borsapy", "tcmb_evds") + "action: series\nseri_kodu: TP.BISPOLFAIZ.TUR\n## gozlemler\n```tsv\n"
          "tarih\tdeger\n2026-08-01\t37\n2026-09-01\t37\n2026-10-01\t36\n2026-11-01\t35\n```\ntoplam_gozlem: 4\n")


@pytest.mark.unit
def test_policy_rate_is_the_bis_series_and_monthly_values_wait_for_their_month_to_end(mcp):
    mcp.reply = ToolResult(POLICY, False)
    out = bm.get_macro_data("tr_policy_rate", "2026-11-20")
    (tool, args), = mcp.calls[0]
    assert args["series_code"] == "TP.BISPOLFAIZ.TUR" and args["start_date"] < "2025-12-09"      # widened for a monthly series
    assert "**Latest:** 36 (2026-10-01)" in out and "| 2026-11-01 |" not in out                  # the 1 Nov value is not known on 20 Nov
    assert "aylık seri" in out and "Frequency: Aylık" in out
    assert "**Latest:** 35 (2026-11-01)" in bm.get_macro_data("tr_policy_rate", "2026-12-09")


@pytest.mark.unit
def test_context_block_gets_the_rates_when_the_key_exists(mcp, clock, monkeypatch):
    monkeypatch.setattr(bm, "_macro_context_lines", REAL_MACRO_CONTEXT)
    daily = (META.replace("borsapy", "tcmb_evds") + "## gozlemler\n```tsv\ntarih\tdeger\n2026-12-07\t39\n2026-12-08\t39\n```\n")

    def reply(calls):
        tool, args = calls[0]
        if tool == "get_macro_data":
            return ToolResult(TUFE, False)
        return ToolResult(POLICY if args["series_code"].startswith("TP.BISPOL") else daily, False)

    mcp.reply = reply
    lines = bm._macro_context_lines()
    assert lines[0].startswith("Son TÜFE") and "TCMB politika faizi (aylık seri, ay sonu değeri): %35 (2026-11-01" in lines[1]
    assert "fonlama maliyeti (politika faizi değildir): %39 (2026-12-08" in lines[2]


@pytest.mark.unit
def test_context_block_has_no_rate_lines_without_the_key(mcp, clock, monkeypatch):
    monkeypatch.setattr(bm, "_macro_context_lines", REAL_MACRO_CONTEXT)
    mcp.reply = lambda calls: ToolResult(TUFE, False) if calls[0][0] == "get_macro_data" else NO_KEY
    assert bm._macro_context_lines() == ["Son TÜFE: yıllık %30.08, aylık %1.11 (2026-11 dönemi; kaynak TCMB)"]


@pytest.mark.unit
def test_macro_coverage_reads_as_one_source_and_names_what_is_missing(mcp, monkeypatch):
    monkeypatch.setattr(router, "get_vendor", lambda category, method=None: "borsa_mcp,fred")

    def reply(calls):
        tool, args = calls[0]
        if tool == "get_macro_data":
            return ToolResult(TUFE, False)
        return ToolResult(USD, False) if tool == "get_historical_data" else NO_KEY

    mcp.reply = reply
    monkeypatch.setitem(router.VENDOR_METHODS["get_macro_indicators"], "fred",
                        lambda *a, **k: (_ for _ in ()).throw(VendorNotConfiguredError("FRED_API_KEY is not set")))
    coverage.reset()
    for name in ("usdtry", "tufe", "tr_funding_cost", "vix"):
        router.route_to_vendor("get_macro_indicators", name, "2026-12-09", None)
    row = next(r for r in coverage.summary() if r["item"] == "Makro göstergeler")
    assert row["source"] == "Borsa MCP (borsapy, tcmb)" and row["status"] == "geldi (kısmen)"
    assert row["missing"] == ["tr_funding_cost", "vix"]
    from tradingagents import consistency as cc

    found = cc.run_checks({"data_coverage": [row]}, "KCHOL.IS", "2026-12-09", None)
    assert any("Makro göstergelerin bir kısmı alınamadı: tr_funding_cost, vix" in f for f in found)
    full = {**row, "status": "geldi", "missing": []}
    assert not any("Makro" in f for f in cc.run_checks({"data_coverage": [full]}, "KCHOL.IS", "2026-12-09", None))


@pytest.mark.unit
def test_coverage_merges_details_of_one_source_only():
    from tradingagents.dataflows.coverage import _merge_details

    assert _merge_details(["Borsa MCP (borsapy)", "Borsa MCP (tcmb)"]) == ["Borsa MCP (borsapy, tcmb)"]
    assert _merge_details(["Borsa MCP (tcmb)", "FRED", "Borsa MCP (tcmb)"]) == ["Borsa MCP (tcmb)", "FRED"]
