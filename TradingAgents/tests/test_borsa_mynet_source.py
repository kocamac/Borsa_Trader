"""Mynet as the server's second statement source: per-table sources in the answer, labels, cache, summaries,
coverage, "Kontrol edilecekler" and the data-confidence rule. The MCP session is mocked (``mcp`` fixture)."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from tests.test_borsa_mcp_vendor import META, _fresh_statement_cache, mcp  # noqa: F401
from tradingagents import consistency, scorecard
from tradingagents.dataflows import coverage
from tradingagents.dataflows.errors import NoMarketDataError
from tradingagents.dataflows.vendors import borsa_cache, borsa_mcp as bm, borsa_summary
from tradingagents.dataflows.vendors.borsa_mcp import ToolResult

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _table(kind, source, header, rows):
    body = "".join("\t".join(r) + "\n" for r in rows)
    return (f"symbol: KCHOL\nstatement_type: {kind}\nperiod: quarterly\ncurrency: TRY\nsource: {source}\n"
            f"```tsv\n{header}\n{body}```\n")


BAL = ("Kalem\t2026Q3\t2025Q3", [["TOPLAM VARLIKLAR", "1000", "800"], ["  Dönem Net Kar/Zararı", "56", "40"]])
INC = ("Kalem\t2026Q3\t2025Q3", [["Satış Gelirleri", "2000", "1500"], ["Ana Ortaklık Payları", "56", "40"]])
CF_YAHOO = ("Kalem\t2026-09-30\t2026-06-30\t2026-03-31\t2025-12-31\t2025-09-30",
            [["Free Cash Flow", "72", "-27", "50", "10", "5"], ["Operating Cash Flow", "75", "-24", "51", "12", "7"]])
CF_PRIMARY = ("Kalem\t2026Q3\t2025Q3", [["Serbest Nakit Akım", "100", "60"], ["Sabit Sermaye Yatırımları", "-70", "-40"]])


def _answer(balance="mynet", income="mynet", cashflow="yfinance", meta_source=None):
    cf = CF_YAHOO if cashflow == "yfinance" else CF_PRIMARY
    meta = META.replace("source: borsapy", f"source: {meta_source or '+'.join(dict.fromkeys([balance, income, cashflow]))}")
    return (meta + _table("balance", balance, *BAL[:1], BAL[1]) + _table("income", income, *INC[:1], INC[1])
            + _table("cashflow", cashflow, cf[0], cf[1]))


@pytest.fixture
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr(borsa_cache, "now", lambda: state["now"])

    def advance(**kw):
        state["now"] = state["now"] + timedelta(**kw)
        bm.clear_statement_cache()

    state["advance"] = advance
    return state


# ------------------------------------------------------------------ parsing

def test_each_table_keeps_its_own_source_line():
    parsed = bm.parse_response(_answer())
    assert parsed.table_types == ["balance", "income", "cashflow"]
    assert parsed.table_sources == ("mynet", "mynet", "yfinance")
    assert parsed.sections["metadata"]["source"] == "mynet+yfinance"


def test_an_older_server_without_per_table_lines_still_parses():
    text = META + "symbol: KCHOL\nstatement_type: balance\nperiod: quarterly\ncurrency: TRY\n```tsv\nKalem\t2026Q3\nTOPLAM VARLIKLAR\t1\n```\n"
    assert bm.parse_response(text).table_sources == (None,)


# ------------------------------------------------------------------ labels in the answer

def test_each_statement_header_names_its_own_source_and_a_mixed_set_says_so(mcp, clock):
    mcp.reply = ToolResult(_answer(), False)
    balance = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    income = bm.get_income_statement("KCHOL.IS", "quarterly", None)
    cashflow = bm.get_cashflow("KCHOL.IS", "quarterly", None)
    assert "| kaynak: Borsa MCP (mynet, ikinci kaynak) |" in balance.splitlines()[0]
    assert "| kaynak: Borsa MCP (mynet, ikinci kaynak) |" in income.splitlines()[0]
    assert "| kaynak: Borsa MCP (yfinance yedeği) |" in cashflow.splitlines()[0]
    assert len(mcp.calls) == 1                                     # still one server call for the three
    for text in (balance, income, cashflow):
        assert "Kaynaklar karışık (bilanço: Mynet (ikinci kaynak); gelir tablosu: Mynet (ikinci kaynak); nakit akışı: Yahoo (yedek))" in text


def test_yahoo_cash_flow_is_not_called_cumulative_and_not_differenced(mcp, clock):
    mcp.reply = ToolResult(_answer(), False)
    out = bm.get_cashflow("KCHOL.IS", "quarterly", None)
    assert "ÇEYREKLİK" in out and "KÜMÜLATİF görünüyor" not in out
    assert "Değerler TEK ÇEYREKTİR" in out
    assert "Aynı dönem kıyası" not in out and "Tek çeyrek değerleri (kümülatiften" not in out
    # TTM = the last four quarters added up (2026Q3 .. 2025Q4 -> 72 - 27 + 50 + 10 = 105 -> shown in billions)
    assert "Serbest nakit akımı (kaynağın tanımı) 0.0" in out
    assert "Serbest nakit akışı marjı: üretilmedi" in out


def test_a_set_wholly_from_the_primary_source_reads_exactly_as_before(mcp, clock):
    mcp.reply = ToolResult(_answer("borsapy", "borsapy", "borsapy"), False)
    out = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert out.splitlines()[0].startswith("# Balance Sheet data for KCHOL.IS (quarterly) | kaynak: Borsa MCP (isyatirim) |")
    assert "karışık" not in out and "ikinci kaynak" not in out


# ------------------------------------------------------------------ disk cache

def test_a_mynet_set_is_stored_with_its_sources_for_24_hours_and_read_back_labelled(mcp, clock):
    mcp.reply = ToolResult(_answer(), False)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    record = json.loads((borsa_cache.cache_dir() / "statements_KCHOL_q.json").read_text(encoding="utf-8"))
    assert record["sources"] == {"balance": "mynet", "income": "mynet", "cashflow": "yfinance"}
    bm.clear_statement_cache()
    inc = bm.get_income_statement("KCHOL.IS", "quarterly", None)
    assert "kaynak: Borsa MCP (mynet, ikinci kaynak, önbellek 2026-12-10) |" in inc and len(mcp.calls) == 1
    cf = bm.get_cashflow("KCHOL.IS", "quarterly", None)
    assert "kaynak: Borsa MCP (yfinance yedeği, önbellek 2026-12-10) |" in cf
    clock["advance"](hours=23)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 1
    clock["advance"](hours=2)
    bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert len(mcp.calls) == 2                                        # Is Yatirim gets its turn again


def test_an_old_primary_record_without_the_new_field_is_still_labelled_isyatirim(mcp, clock):
    bm_record = {"source": "borsapy", "newest_period": "2026Q3",
                 "content": {"balance": [["Kalem", "2026Q3"], ["TOPLAM VARLIKLAR", "1"]]}}
    borsa_cache.write("statements_KCHOL_q", bm_record)
    assert "kaynak: Borsa MCP (isyatirim, önbellek 2026-12-10) |" in bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert mcp.calls == []


def test_a_stale_mynet_statement_is_refused_like_any_other(mcp, clock, monkeypatch):
    monkeypatch.setattr(bm, "STATEMENT_MAX_AGE_DAYS", 200)
    old = _answer().replace("2026Q3", "2025Q1").replace("2025Q3", "2024Q1")
    mcp.reply = ToolResult(old, False)
    with pytest.raises(NoMarketDataError, match="stale"):
        bm.get_balance_sheet("KCHOL.IS", "quarterly", None)


# ------------------------------------------------------------------ summaries across tables

def _tables(cashflow):
    return {"balance": [["Kalem", "2026Q3"], ["  Dönem Net Kar/Zararı", "56000000000"]],
            "income": [["Kalem", "2026Q3"], ["Satış Gelirleri", "2000000000000"], ["Ana Ortaklık Payları", "56000000000"]],
            "cashflow": cashflow}


def test_free_cash_flow_margin_is_formed_only_when_the_tables_tie_and_share_a_base():
    cash = [["Kalem", "2026Q3"], ["Serbest Nakit Akım", "100000000000"]]
    sources = {"balance": "mynet", "income": "mynet", "cashflow": "borsapy"}
    out = borsa_summary.build("cashflow", _tables(cash), True, sources)
    assert "Serbest nakit akışı marjı (2026Q3, 9A kümülatif): 5.0%" in out
    tables = _tables(cash)
    tables["balance"] = [["Kalem", "2026Q3"], ["  Dönem Net Kar/Zararı", "5600000000"]]     # off by a factor of ten
    out = borsa_summary.build("cashflow", tables, True, sources)
    assert "marjı: üretilmedi (net kâr bilançoda ve gelir tablosunda tutmadığı" in out and "5.0%" not in out
    out = borsa_summary.build("cashflow", _tables(cash), True, {"balance": "mynet", "income": "mynet", "cashflow": "yfinance"})
    assert "marjı: üretilmedi (nakit akışı Yahoo'dan çeyreklik" in out


def test_no_cross_table_note_when_every_table_comes_from_one_source():
    cash = [["Kalem", "2026Q3"], ["Serbest Nakit Akım", "100000000000"]]
    same = {"balance": "mynet", "income": "mynet", "cashflow": "mynet"}
    assert "marjı" not in borsa_summary.build("cashflow", _tables(cash), True, same)
    assert "marjı" not in borsa_summary.build("cashflow", _tables(cash), True, None)


# ------------------------------------------------------------------ coverage, checks, confidence

def test_coverage_marks_the_second_source_apart_from_a_plain_backup():
    coverage.reset()
    coverage.record("get_balance_sheet", "borsa_mcp", coverage.ARRIVED, [("borsa_mcp", "geldi")], "Borsa MCP (mynet, ikinci kaynak)")
    coverage.record("get_cashflow", "borsa_mcp", coverage.ARRIVED, [("borsa_mcp", "geldi")], "Borsa MCP (yfinance yedeği)")
    rows = {r["item"]: r for r in coverage.summary()}
    assert rows["Bilanço"]["status"] == "geldi (ikinci kaynak, yedek)" and rows["Bilanço"]["source"] == "Borsa MCP (mynet, ikinci kaynak)"
    assert rows["Nakit akışı"]["status"] == "geldi (yedek kaynak)"
    coverage.reset()


ROWS = [
    {"item": "Bilanço", "source": "Borsa MCP (mynet, ikinci kaynak)", "status": "geldi (ikinci kaynak, yedek)"},
    {"item": "Gelir tablosu", "source": "Borsa MCP (mynet, ikinci kaynak)", "status": "geldi (ikinci kaynak, yedek)"},
    {"item": "Nakit akışı", "source": "Borsa MCP (yfinance yedeği)", "status": "geldi (yedek kaynak)"},
]


def test_checks_box_names_the_source_of_every_table():
    lines = consistency._coverage({"data_coverage": ROWS}, "KCHOL.IS")
    assert "Bilanço: İş Yatırım yerine Mynet'ten geldi (ikinci kaynak; birincil değil)." in lines
    assert any(l.startswith("Nakit akışı: yedek kaynaktan geldi") for l in lines)
    assert ("Mali tablolar karışık kaynaktan geldi (bilanço: Mynet; gelir tablosu: Mynet; nakit akışı: Yahoo) — "
            "kaynaklar karışık, tablolar arası oranlar dikkatle okunmalı.") in lines


def test_a_single_second_source_table_is_flagged_but_does_not_claim_a_mix():
    rows = [dict(r, source="Borsa MCP (mynet, ikinci kaynak)", status="geldi (ikinci kaynak, yedek)") for r in ROWS]
    lines = consistency._coverage({"data_coverage": rows}, "KCHOL.IS")
    assert len(lines) == 3 and not any("karışık" in l for l in lines)


def test_second_source_limits_the_data_confidence_like_a_backup_but_no_harder():
    level, reasons = scorecard.data_confidence(ROWS, [], 0, None)
    assert level == "Orta"
    assert "Bilanço ikinci kaynaktan (Mynet) geldi; kaynak birincil değil" in reasons
    assert "Nakit akışı yedek kaynaktan geldi" in reasons
    only_mynet = [dict(r, source="Borsa MCP (mynet, ikinci kaynak)", status="geldi (ikinci kaynak, yedek)") for r in ROWS[:2]]
    level, reasons = scorecard.data_confidence(only_mynet, [], 0, None)
    assert level == "Orta" and len(reasons) == 2
    primary = [{"item": i, "source": "Borsa MCP (isyatirim)", "status": "geldi"} for i in ("Bilanço", "Gelir tablosu", "Nakit akışı")]
    assert scorecard.data_confidence(primary, [], 0, None) == ("Yüksek", [])
