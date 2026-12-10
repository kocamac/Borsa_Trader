"""Computed statement summaries, sector note and the "Güncel bağlam" block.

Expected numbers come from the real KCHOL.IS answer saved in tests/fixtures/borsa_mcp (hand-derived
in the comments); nothing here reaches a network.
"""

from pathlib import Path

import pytest

from tests.test_borsa_mcp_vendor import REAL_FX_CONTEXT, REAL_SECTOR_OF, _fresh_statement_cache, mcp  # noqa: F401
from tradingagents.dataflows.vendors import borsa_cache, borsa_mcp as bm, borsa_summary as bs
from tradingagents.dataflows.vendors.borsa_mcp import ToolResult

FIXTURES = Path(__file__).parent / "fixtures" / "borsa_mcp"
SAMPLE = (FIXTURES / "statements_quarterly_all.txt").read_text(encoding="utf-8")


def _tables(text=SAMPLE):
    parsed = bm.parse_response(text)
    return {k: t for k, t in zip(parsed.table_types, parsed.tables) if k}


def _line(block: str, start: str) -> str:
    return next(line for line in block.splitlines() if line.strip().startswith(start))


@pytest.fixture(scope="module")
def tables():
    return _tables()


# ------------------------------------------------------------------ income

@pytest.mark.unit
def test_single_quarters_come_from_the_cumulative_columns(tables):
    block = bs.build("income", tables, True)
    assert block.startswith(bs.HEADING)
    rows = {line.split("|")[0].strip(): [c.strip() for c in line.split("|")[1:]]
            for line in block.splitlines() if line.startswith("  ") and "|" in line}
    # 2026Q1 = 494.1; Q2 = 1180.5 - 494.1 = 686.4; Q3 = 2002.4 - 1180.5 = 821.9; 2025Q4 = 2285.7 - 1689.6 = 596.1
    assert rows["Kalem"][-3:] == ["2026Q1", "2026Q2", "2026Q3"]
    assert rows["Hasılat"][-4:] == ["596.1", "494.1", "686.4", "821.9"]
    # parent net profit: Q3 = 56.4 - 20.3 = 36.1
    assert rows["Ana ortaklık net kârı"][-1] == "36.1"


@pytest.mark.unit
def test_like_for_like_comparison_never_mixes_period_lengths(tables):
    block = bs.build("income", tables, True)
    assert "Aynı dönem kıyası (9A 2026 vs 9A 2025" in block
    # 9M 2026 vs 9M 2025: 2002.4 vs 1689.6 -> +18.5%  (the 081626 report compared it with six months, +57%)
    assert "Hasılat: 2002.4 vs 1689.6 (+18.5%)" in block
    assert "+57" not in block and "1029.3" not in _line(block, "Hasılat:")


@pytest.mark.unit
def test_no_comparison_when_the_same_period_of_last_year_is_missing(tables):
    cut = {"income": [[c for i, c in enumerate(row) if i not in (5,)] for row in tables["income"]]}   # drop 2025Q3
    block = bs.build("income", cut, True)
    line = _line(block, "Hasılat:")
    assert "kıyas yok (9A 2025 veride yok)" in line
    assert "1029" not in line      # the 2025Q2 (six-month) figure must not stand in
    assert "TTM): hesaplanamadı" in block


@pytest.mark.unit
def test_trailing_twelve_months(tables):
    block = bs.build("income", tables, True)
    # 2285.7 (2025) + 2002.4 (9M 2026) - 1689.6 (9M 2025) = 2598.5
    assert "Son 12 ay (TTM, 2026Q3 sonu): Hasılat 2598.5" in block


@pytest.mark.unit
def test_margins_for_the_same_periods(tables):
    block = bs.build("income", tables, True)
    assert "Marjlar (9A 2026 | 9A 2025 | 2025 yıl):" in block
    assert "Brüt marj: 26.6% | 25.4% | 25.5%" in block          # 532.3/2002.4, 428.8/1689.6, 583.5/2285.7
    assert "Net marj (ana ortaklık): 2.8% | 1.1% | 1.2%" in block


@pytest.mark.unit
def test_a_year_end_latest_period_needs_no_subtraction():
    t = {"income": [["Kalem", "2025Q4", "2025Q3", "2025Q2", "2025Q1", "2024Q4", "2024Q3", "2024Q2", "2024Q1"],
                    ["Satış Gelirleri", "400e9", "300e9", "200e9", "100e9", "350e9", "260e9", "170e9", "80e9"]]}
    t["income"][1] = [t["income"][1][0]] + [str(int(float(x))) for x in t["income"][1][1:]]
    block = bs.build("income", t, True)
    assert "Son dönem: 2025Q4 (12A (yıl) kümülatif)" in block
    assert "Hasılat: 400.0 vs 350.0 (+14.3%)" in block
    assert "TTM, 2025Q4 sonu): Hasılat 400.0" in block


@pytest.mark.unit
def test_percent_is_not_computed_against_a_negative_base():
    t = {"cashflow": [["Kalem", "2026Q3", "2025Q3"],
                      ["İşletme Faaliyetlerinden Kaynaklanan Net Nakit", "137474000000", "-60596000000"]]}
    block = bs.build("cashflow", t, True)
    assert "137.5 vs -60.6 (n/a (önceki dönem negatif))" in block


@pytest.mark.unit
def test_missing_rows_are_reported_not_guessed():
    t = {"income": [["Kalem", "2026Q3", "2025Q3"], ["Faiz Gelirleri", "1", "1"]]}      # a bank-style layout
    block = bs.build("income", t, True)
    assert "hesaplanamadı" in block and "Satış Gelirleri" in block
    assert bs.build("income", {}, True) == ""


@pytest.mark.unit
def test_annual_tables_compare_year_on_year():
    t = {"income": [["Kalem", "2025", "2024"], ["Satış Gelirleri", "2285718723324", "2109315480190"]]}
    block = bs.build("income", t, False)
    assert "Son dönem: 2025 (yıllık)" in block and "Hasılat: 2285.7 vs 2109.3 (+8.4%)" in block


# ------------------------------------------------------- cash flow, balance

@pytest.mark.unit
def test_cashflow_singles_and_free_cash_flow(tables):
    block = bs.build("cashflow", tables, True)
    # operating cash flow: Q3 = 137.5 - (-9.8) = 147.2; Q2 = -9.8 - 76.3 = -86.1
    line = _line(block, "İşletme nakit akışı |")
    assert line.rstrip().endswith("76.3 | -86.1 | 147.2")
    assert "Serbest nakit akımı (kaynağın tanımı): 43.9 vs -175.6" in block


@pytest.mark.unit
def test_balance_headline_items(tables):
    block = bs.build("balance", tables, True)
    assert "Toplam varlıklar | 6736.2 | 6610.7 | +1.9%" in block
    assert "Ana ortaklığa ait özkaynak | 851.8 | 842.1 | +1.2%" in block
    assert "Nakit ve nakit benzerleri | 453.3 | 446.1 |" in block
    assert "vade ayrımı yok" in block      # the single "Finansal Borçlar" row is not presented as a total


# ----------------------------------------------------------- in the answers

@pytest.mark.unit
def test_income_answer_carries_the_block_right_after_the_header(mcp):
    mcp.reply = ToolResult(SAMPLE, False)
    out = bm.get_income_statement("KCHOL.IS", "quarterly", None)
    lines = out.splitlines()
    assert lines[0].startswith("# Income Statement data for KCHOL.IS")
    assert lines[1] == bs.HEADING
    assert "Hasılat: 2002.4 vs 1689.6 (+18.5%)" in out
    assert out.index(bs.HEADING) < out.index("Item,2026Q3")
    assert "Satış Gelirleri,2002352" in out       # the table itself is still there


@pytest.mark.unit
def test_balance_answer_gets_the_sector_note_for_financial_groups(mcp, monkeypatch):
    mcp.reply = ToolResult(SAMPLE, False)
    monkeypatch.setattr(bm, "_sector_of", lambda code: "MALİ KURULUŞLAR")
    out = bm.get_balance_sheet("KCHOL.IS", "quarterly", None)
    assert "Not (sektör: MALİ KURULUŞLAR): konsolide tabloda finans kuruluşu bulunduğu için cari oran" in out
    monkeypatch.setattr(bm, "_sector_of", lambda code: "ENERJİ")
    bm.clear_statement_cache()
    assert "sektör:" not in bm.get_balance_sheet("KCHOL.IS", "quarterly", None).split("Item,")[0]


@pytest.mark.unit
@pytest.mark.parametrize("sector,expected", [
    ("MALİ KURULUŞLAR", True), ("BANKALAR", True), ("Sigorta", True), ("HOLDİNG VE YATIRIM", True),
    ("Financial Services", True), ("ENERJİ", False), ("Industrials", False), ("", False), (None, False)])
def test_sector_list_is_small_and_explicit(sector, expected):
    assert bool(bm.sector_note(sector)) is expected


@pytest.mark.unit
def test_sector_lookup_uses_the_cached_profile_and_survives_failures(mcp):
    mcp.reply = ToolResult("## metadata\nsource: yfinance\n## profile\nsector: MALİ KURULUŞLAR\n", False)
    assert REAL_SECTOR_OF("KCHOL") == "MALİ KURULUŞLAR"
    n = len(mcp.calls)
    assert REAL_SECTOR_OF("KCHOL") == "MALİ KURULUŞLAR" and len(mcp.calls) == n      # 24 h cache
    mcp.reply = ToolResult("boom", True)
    assert REAL_SECTOR_OF("OTHER") is None


# ------------------------------------------------------------------ context

@pytest.mark.unit
def test_context_block_has_live_rates_and_the_closing_rule(mcp, monkeypatch):
    monkeypatch.setattr(bm, "_fx_context", REAL_FX_CONTEXT)
    usd, eur = (FIXTURES / "fx_quote_usd_eur.txt").read_text(encoding="utf-8").split("===")[1:3]
    mcp.reply = [ToolResult(usd.split("\n", 1)[1], False), ToolResult(eur.split("\n", 1)[1], False)]
    block = bm._context_block("KOÇ HOLDİNG A.Ş.", "MALİ KURULUŞLAR", "461026300000")
    assert "USD/TRY: 51.0465 (kayıt tarihi 2026-12-08)" in block
    assert "EUR/TRY: 55.5239 (kayıt tarihi 2026-12-08)" in block
    assert "Şirket: KOÇ HOLDİNG A.Ş. | Sektör: MALİ KURULUŞLAR | Piyasa değeri: 461.0 milyar TRY" in block
    assert block.rstrip().endswith("hatırladığın değeri kullanma.")
    assert [t for t, _ in mcp.calls[-1]] == ["get_quote", "get_quote"]
    assert {a["market"] for _, a in mcp.calls[-1]} == {"fx"} and {a["symbol"] for _, a in mcp.calls[-1]} == {"USD", "EUR"}


@pytest.mark.unit
def test_context_block_is_written_without_rates_when_the_quote_fails(mcp, monkeypatch):
    monkeypatch.setattr(bm, "_fx_context", REAL_FX_CONTEXT)
    mcp.reply = ToolResult("Internal server error", True)
    block = bm._context_block("KOÇ", "X", None)
    assert "Kur: alınamadı" in block and "USD/TRY" not in block and "hatırladığın" in block
    from tradingagents.dataflows.errors import VendorUnavailableError

    def down(calls, timeout=None):
        raise VendorUnavailableError("down")

    monkeypatch.setattr(bm, "call_tools", down)
    assert "Kur: alınamadı" in bm._context_block("KOÇ", "X", None)       # analysis does not stop


@pytest.mark.unit
def test_fundamentals_ends_with_the_context_block_and_the_sector_note(mcp, monkeypatch):
    monkeypatch.setattr(bm, "_fx_context", lambda: ["USD/TRY: 51.0465 (kayıt tarihi 2026-12-08)"])
    profile = "## metadata\nsource: yfinance\n## profile\nsymbol: KCHOL\nname: KCHOL\nsector: MALİ KURULUŞLAR\nmarket_cap: 461026300000\n"
    mcp.reply = [ToolResult(profile, False)] * 4
    out = bm.get_fundamentals("KCHOL.IS", None)
    assert "Not (sektör: MALİ KURULUŞLAR)" in out
    tail = out[out.index("## Güncel bağlam"):]
    assert "USD/TRY: 51.0465" in tail and "Sektör: MALİ KURULUŞLAR" in tail and "461.0 milyar TRY" in tail
