"""CLI guards: the symbol check before any model call, the stop after empty analysts,
the data-coverage summary and usage.json."""

import json

import pytest
import typer
from langchain_core.messages import AIMessage, ToolMessage

from cli import guards, selections
from tradingagents.dataflows import coverage, router
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError

NO_DATA = "NO_DATA_AVAILABLE: No usable market data for 'X'"
OK_CSV = "# Stock data for X\n\nDate,Close\n2026-12-08,1\n"


@pytest.fixture
def probe(monkeypatch):
    """Control what the price probe returns: a dict symbol -> text."""
    answers = {}

    def fake(method, symbol, start, end):
        out = answers.get(symbol, NO_DATA)
        if isinstance(out, Exception):
            raise out
        return out

    monkeypatch.setattr(guards, "route_to_vendor", fake)
    return answers


# ------------------------------------------------------------ resolve_ticker

@pytest.mark.unit
def test_a_symbol_with_data_is_left_alone(probe, monkeypatch):
    probe["KCHOL"] = OK_CSV            # e.g. a US-listed code that happens to match
    monkeypatch.setattr(guards, "_lookup_bist", lambda t: pytest.fail("must not search"))
    assert guards.resolve_ticker("KCHOL", "2026-12-08", interactive=False) == "KCHOL"


@pytest.mark.unit
def test_bist_code_without_suffix_continues_as_is_when_not_interactive(probe, monkeypatch, capsys):
    monkeypatch.setattr(guards, "_lookup_bist", lambda t: ("KCHOL", "KOÇ HOLDİNG A.Ş."))
    assert guards.resolve_ticker("KCHOL", "2026-12-08", interactive=False) == "KCHOL.IS"
    assert "KCHOL.IS" in capsys.readouterr().out


@pytest.mark.unit
@pytest.mark.parametrize("answer,expected", [(True, "KCHOL.IS"), (False, None)])
def test_interactive_run_asks_before_switching(probe, monkeypatch, answer, expected):
    monkeypatch.setattr(guards, "_lookup_bist", lambda t: ("KCHOL", "KOÇ HOLDİNG A.Ş."))
    asked = []
    monkeypatch.setattr(guards.typer, "confirm", lambda q, default=True: asked.append(q) or answer)
    if expected:
        assert guards.resolve_ticker("KCHOL", "2026-12-08", interactive=True) == expected
    else:
        with pytest.raises(typer.Exit):
            guards.resolve_ticker("KCHOL", "2026-12-08", interactive=True)
    assert "KCHOL bulunamadı; KCHOL.IS (KOÇ HOLDİNG A.Ş., BIST) olarak devam edilsin mi?" in asked[0]


@pytest.mark.unit
def test_unknown_symbol_ends_the_run_with_no_model_call(probe, monkeypatch, capsys):
    monkeypatch.setattr(guards, "_lookup_bist", lambda t: None)
    with pytest.raises(typer.Exit) as exc:
        guards.resolve_ticker("XXXXQQ", "2026-12-08", interactive=False)
    assert exc.value.exit_code == 1
    assert "token: 0" in capsys.readouterr().out


@pytest.mark.unit
def test_force_lets_an_unknown_symbol_through(probe, monkeypatch):
    monkeypatch.setattr(guards, "_lookup_bist", lambda t: None)
    assert guards.resolve_ticker("XXXXQQ", "2026-12-08", interactive=False, force=True) == "XXXXQQ"


@pytest.mark.unit
def test_suffixed_symbol_without_data_is_never_searched_on_bist(probe, monkeypatch):
    monkeypatch.setattr(guards, "_lookup_bist", lambda t: pytest.fail("a suffixed symbol is not guessed at"))
    with pytest.raises(typer.Exit):
        guards.resolve_ticker("XXXX.IS", "2026-12-08", interactive=False)


@pytest.mark.unit
def test_vendors_down_is_reported_as_unverifiable(probe, monkeypatch, capsys):
    probe["KCHOL.IS"] = "DATA_UNAVAILABLE: no configured vendor could serve get_stock_data"
    with pytest.raises(typer.Exit):
        guards.resolve_ticker("KCHOL.IS", "2026-12-08", interactive=False)
    assert "doğrulanamadı" in capsys.readouterr().out


@pytest.mark.unit
def test_probe_goes_through_the_router_chain(monkeypatch):
    # The real route_to_vendor: borsa_mcp steps aside for a US symbol, the next vendor answers.
    monkeypatch.undo()
    from unittest.mock import patch

    from tradingagents.dataflows.config import get_config, set_config

    saved = dict(get_config()["data_vendors"])
    set_config({"data_vendors": {**saved, "core_stock_apis": "borsa_mcp,yfinance"}})
    try:
        with patch.dict(router.VENDOR_METHODS["get_stock_data"], {"yfinance": lambda *a, **k: OK_CSV}):
            assert guards.probe_prices("NVDA", "2026-12-08") == ("ok", "")
        with patch.dict(router.VENDOR_METHODS["get_stock_data"],
                        {"yfinance": lambda s, *a, **k: (_ for _ in ()).throw(NoMarketDataError(s))}):
            assert guards.probe_prices("NVDA", "2026-12-08")[0] == "no_data"
    finally:
        set_config({"data_vendors": saved})


# --------------------------------------------------------------- DataMonitor

def _tool(name, text):
    return ToolMessage(content=text, name=name, tool_call_id="1")


@pytest.mark.unit
def test_monitor_stops_when_every_core_analyst_got_only_sentinels():
    m = guards.DataMonitor(["market", "news", "fundamentals"])
    for msg in (_tool("get_stock_data", NO_DATA), _tool("get_indicators", "DATA_UNAVAILABLE: x"),
                _tool("get_fundamentals", NO_DATA), _tool("get_balance_sheet", NO_DATA),
                _tool("get_news", "real news"), AIMessage(content="report")):
        m.observe(msg)
    assert m.should_stop() and set(m.empty_analysts()) == {"market", "fundamentals"}
    assert "get_stock_data" in m.missing()


@pytest.mark.unit
def test_monitor_keeps_going_when_any_core_data_arrived():
    m = guards.DataMonitor(["market", "fundamentals"])
    m.observe(_tool("get_stock_data", OK_CSV))
    m.observe(_tool("get_fundamentals", NO_DATA))
    assert not m.should_stop()


@pytest.mark.unit
def test_monitor_ignores_runs_without_core_analysts():
    m = guards.DataMonitor(["news"])
    m.observe(_tool("get_news", NO_DATA))
    assert not m.should_stop()


@pytest.mark.unit
def test_monitor_knows_when_the_selected_analysts_are_done():
    m = guards.DataMonitor(["market", "news"])
    assert not m.analysts_done({"market_report": "x"})
    assert m.analysts_done({"market_report": "x", "news_report": "y"})


# ------------------------------------------------------------ coverage / usage

@pytest.mark.unit
def test_router_records_sources_and_summary_reads_them(monkeypatch):
    from unittest.mock import patch

    from tradingagents.dataflows.config import get_config, set_config

    saved = dict(get_config()["data_vendors"])
    set_config({"data_vendors": {**saved, "fundamental_data": "borsa_mcp,yfinance",
                                 "news_data": "borsa_mcp,yfinance"}})
    coverage.reset()

    def down(*a, **k):
        raise VendorUnavailableError("down")

    try:
        with patch.dict(router.VENDOR_METHODS["get_balance_sheet"], {"borsa_mcp": down, "yfinance": lambda *a, **k: "CSV"}), \
                patch.dict(router.VENDOR_METHODS["get_news"], {"borsa_mcp": down, "yfinance": down}):
            router.route_to_vendor("get_balance_sheet", "KCHOL.IS", "quarterly", None)
            router.route_to_vendor("get_news", "KCHOL.IS", "2026-12-01", "2026-12-08")
    finally:
        set_config({"data_vendors": saved})
    rows = {r["item"]: r for r in coverage.summary()}
    assert rows["Bilanço"] == {"item": "Bilanço", "source": "Yahoo", "status": "geldi"}
    assert rows["Şirket haberleri"]["status"] == "ulaşılamadı"
    assert rows["Şirket haberleri"]["source"] == "Borsa MCP → Yahoo"
    assert "| Bilanço | Yahoo | geldi |" in coverage.as_markdown(coverage.summary())


@pytest.mark.unit
def test_report_carries_the_coverage_table(tmp_path):
    from tradingagents.reporting import write_report_tree

    state = {"trade_date": "2026-12-08", "market_report": "m",
             "data_coverage": [{"item": "Bilanço", "source": "Borsa MCP", "status": "geldi"}]}
    md = write_report_tree(state, "KCHOL.IS", tmp_path)
    assert "## Veri kapsamı" in md.read_text(encoding="utf-8")
    assert "Veri kapsamı" in (tmp_path / "complete_report.html").read_text(encoding="utf-8")


@pytest.mark.unit
def test_usage_json_holds_counts_only(tmp_path):
    path = guards.write_usage(tmp_path, {"tokens_in": 10, "tokens_out": 5, "llm_calls": 2, "tool_calls": 3},
                              ticker="KCHOL.IS", trade_date="2026-12-08", seconds=12.34,
                              config={"quick_think_llm": "q", "deep_think_llm": "d"})
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["tokens_in"] == 10 and data["tokens_out"] == 5 and data["llm_calls"] == 2
    assert data["seconds"] == 12.3 and data["stopped_early"] is False


# ------------------------------------------------------------ BIST defaults

@pytest.mark.unit
def test_sentiment_is_not_prechecked_for_bist_symbols():
    assert selections.default_analysts("KCHOL.IS", None) == ["market", "news", "fundamentals"]
    assert selections.default_analysts("kchol.is", ["market", "social"]) == ["market"]
    assert selections.default_analysts("NVDA", ["market", "social"]) == ["market", "social"]
    assert selections.default_analysts("NVDA", None) is None
