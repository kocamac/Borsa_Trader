"""BIST news: KAP bodies, the bulk-notice filter, KAP + Yahoo in two sections, no model DCF in fundamentals,
and the consistency rules on target prices and unread disclosures.

Shapes are the real ones (docs/borsa-mcp/ornek-yanitlar/kap_haber_*.txt); Borsa MCP and Yahoo are mocked.
"""

import pathlib
from datetime import timedelta

import pytest

from tests.test_borsa_mcp_vendor import META, _fresh_statement_cache, mcp  # noqa: F401
from tradingagents import consistency as cc
from tradingagents.dataflows import coverage
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError
from tradingagents.dataflows.vendors import borsa_cache, borsa_mcp as bm
from tradingagents.dataflows.vendors.borsa_mcp import ToolResult

DETAIL = (pathlib.Path(__file__).parent / "fixtures" / "borsa_mcp" / "kap_detay.txt").read_text(encoding="utf-8")
MULTI = "***" + " ** ".join(["AKYHO", "HLGYO", "TRILC", "IZFAS", "INFO", "KCHOL", "AKSUE"]) + "*** MKK (SPK İşlem Yasağı Nedeniyle Pay Duyurusu)"
ROWS = [
    ("n1", "***KCHOL*** KOÇ HOLDİNG A.Ş. (Finansal Duran Varlık Edinimi)", "07 Ara 2026 08:30", '["KCHOL"]'),
    ("n2", MULTI, "03 Ara 2026 09:00", '["AKYHO","HLGYO","TRILC","IZFAS","INFO","KCHOL","AKSUE"]'),
    ("n3", "***KCHOL*** KOÇ HOLDİNG A.Ş. (Özel Durum Açıklaması (Genel))", "01 Ara 2026 19:04", '["KCHOL"]'),
]


def _list(rows=ROWS):
    body = "".join(f"{i}\t{t}\t{t}\tKAP\thttps://x/{i}\t{d}\t{s}\n" for i, t, d, s in rows)
    return META.replace("borsapy", "mynet") + "symbol: KCHOL\n## news\n```tsv\nid\ttitle\tsummary\tsource\turl\tpublished_date\tsymbols\n" + body + "```\n"


@pytest.fixture(autouse=True)
def _reset_notes():
    coverage.reset()
    yield
    coverage.reset()


def _run(mcp, detail=ToolResult(DETAIL, False), rows=ROWS):
    mcp.reply = ToolResult(_list(rows), False)
    mcp.detail = detail
    return bm.get_news("KCHOL.IS", "2026-11-25", "2026-12-09")


# ----------------------------------------------------------------- KAP detail

@pytest.mark.unit
def test_company_specific_disclosures_get_their_body_and_bulk_ones_go_last_in_one_line(mcp):
    out = _run(mcp)
    assert "Güntner Group GmbH" in out and "İçerik (KAP bildiriminden):" in out
    assert mcp.detail_calls == ["n1", "n3"]                         # the bulletin is never fetched
    assert "base64" not in out and "![" not in out and "oda\\_" not in out
    last = out.strip().splitlines()[-1]
    assert last.startswith("Toplu duyuru (şirkete özel değil") and "SPK İşlem Yasağı Nedeniyle Pay Duyurusu" in last
    assert out.index("Finansal Duran Varlık Edinimi") < out.index("Toplu duyuru")
    assert "yalnız başlık" not in out.lower() and coverage.notes() == []


@pytest.mark.unit
def test_symbol_count_decides_bulk_whichever_field_shows_it():
    many = '["' + '","'.join(f"S{i}" for i in range(6)) + '"]'
    assert bm._is_bulk("***KCHOL*** x", many) and not bm._is_bulk("***KCHOL*** x", '["KCHOL"]')
    assert bm._is_bulk(MULTI, '["KCHOL"]')                          # title lists more than five codes
    five = "***" + " ** ".join(["AAAAA", "BBBBB", "CCCCC", "DDDDD", "EEEEE"]) + "*** x"
    assert not bm._is_bulk(five, "[]")                              # exactly five is still the company's


@pytest.mark.unit
def test_at_most_five_details_are_fetched_newest_first(mcp):
    rows = [(f"id{i}", f"***KCHOL*** KOÇ (Konu {i})", f"0{i} Ara 2026 10:00", '["KCHOL"]') for i in range(1, 8)]
    out = _run(mcp, rows=rows)
    assert mcp.detail_calls == ["id7", "id6", "id5", "id4", "id3"]
    assert out.count("Yalnız başlık var; içeriği tahmin etme.") == 2
    assert len(coverage.notes()) == 2 and "Konu 2" in " ".join(coverage.notes())


@pytest.mark.unit
def test_failed_detail_keeps_the_headline_and_says_so(mcp):
    out = _run(mcp, detail=ToolResult("error: page not found", True))
    assert "Finansal Duran Varlık Edinimi" in out and out.count("İçerik alınamadı.") == 2
    assert "içeriğini tahmin etme" in out
    assert len(mcp.detail_calls) == 2                                # one try each, no retry
    assert any("Finansal Duran Varlık Edinimi" in n for n in coverage.notes())


@pytest.mark.unit
def test_detail_is_cached_thirty_days(mcp, monkeypatch):
    from datetime import UTC, datetime

    now = {"t": datetime(2026, 12, 9, 12, tzinfo=UTC)}
    monkeypatch.setattr(borsa_cache, "now", lambda: now["t"])
    _run(mcp)
    assert mcp.detail_calls == ["n1", "n3"]
    _run(mcp)
    assert mcp.detail_calls == ["n1", "n3"]                          # second request: from disk
    now["t"] += timedelta(days=29)
    _run(mcp)
    assert mcp.detail_calls == ["n1", "n3"]
    now["t"] += timedelta(days=2)
    _run(mcp)
    assert mcp.detail_calls == ["n1", "n3", "n1", "n3"]
    assert borsa_cache.NEWS_DETAIL_TTL == timedelta(days=30)


@pytest.mark.unit
def test_detail_cleaner_keeps_label_value_pairs_and_drops_scaffolding():
    text = bm._clean_kap_detail(DETAIL)
    assert "Edinilen Finansal Duran Varlığın Ünvanı: Güntner Group GmbH" in text
    assert "Konuya İlişkin Daha Önce Yapılan Açıklamanın Tarihi: 01.12.2026" in text
    assert "Yapılan Açıklama Düzeltme mi?" not in text               # 'Hayır' flags are noise
    assert "CONSOLIDATION" not in text and "base64" not in text and "---" not in text
    assert len(bm._clean_kap_detail(DETAIL * 5, 300)) <= 302


@pytest.mark.unit
def test_detail_cleaner_drops_the_page_footer_and_says_when_only_page_one_was_read():
    tail = "\n---\n*Sayfa 1/5 - Sonraki sayfa için sayfa numarasını belirtin*\nsummary: x\nsource: KAP\nurl: u\npublished_date:\npage: 1\ntotal_pages: 5\n"
    text = bm._clean_kap_detail(DETAIL + tail)
    assert "summary:" not in text and "Sayfa 1/5" not in text and "total_pages" not in text and "\n---" not in text
    assert text.endswith("(Bildirimin yalnız 1. sayfası okundu; toplam 5 sayfa.)")
    assert "yalnız 1. sayfası" not in bm._clean_kap_detail(DETAIL + "\ntotal_pages: 1\n")


# ------------------------------------------------------------ KAP + Yahoo

PRESS = "## KCHOL.IS News, from 2026-11-25 to 2026-12-09:\n\n### Koc Holding buys Guentner (Reuters)\n"


@pytest.mark.unit
def test_both_sources_two_sections_and_source_label(mcp, monkeypatch):
    monkeypatch.setattr(bm, "_yahoo_press", lambda *a: PRESS)
    out = _run(mcp)
    assert "## KAP bildirimleri (Borsa MCP (mynet))" in out and "## Basın haberleri (Yahoo)" in out
    assert out.index("## KAP") < out.index("Güntner Group") < out.index("## Basın") < out.index("Reuters")
    assert coverage.source_detail(out) == "Borsa MCP (mynet) + Yahoo"


@pytest.mark.unit
def test_kap_alone_when_yahoo_is_down(mcp):                         # the autouse default: Yahoo unavailable
    out = _run(mcp)
    assert "## Basın" not in out and coverage.source_detail(out) == "Borsa MCP (mynet)"


@pytest.mark.unit
def test_yahoo_alone_when_kap_is_down(mcp, monkeypatch):
    monkeypatch.setattr(bm, "_yahoo_press", lambda *a: PRESS)
    mcp.reply = ToolResult("Internal server error", True)
    out = bm.get_news("KCHOL.IS", "2026-11-25", "2026-12-09")
    assert "## Basın haberleri (Yahoo)" in out and "Reuters" in out and "KAP bildirimleri alınamadı" in out
    assert coverage.source_detail(out).startswith("Yahoo")


@pytest.mark.unit
def test_both_down_raises_the_kap_error(mcp):
    mcp.reply = ToolResult("Internal server error", True)
    with pytest.raises(VendorUnavailableError):
        bm.get_news("KCHOL.IS", "2026-11-25", "2026-12-09")


@pytest.mark.unit
def test_yahoo_gap_note_is_not_a_press_section(mcp, monkeypatch):
    monkeypatch.setattr(bm, "_yahoo_press", lambda *a: "<Yahoo Finance news unavailable for 2026-11-25..2026-12-09: sample>")
    assert "## Basın" not in _run(mcp)


@pytest.mark.unit
def test_us_symbols_never_reach_the_press_source(mcp, monkeypatch):
    def boom(*a):
        raise AssertionError("Yahoo must not be asked from Borsa MCP for a non-BIST symbol")

    monkeypatch.setattr(bm, "_yahoo_press", boom)
    with pytest.raises(NoMarketDataError):
        bm.get_news("AAPL", "2026-12-01", "2026-12-08")


# -------------------------------------------------------- no model DCF

BUFFETT = META + (
    "symbol: KCHOL\n## buffett\nowner_earnings: 20716\noe_yield: 0.05\ndcf_intrinsic_value: 485.24\n"
    "safety_margin: 0.6247\nbuffett_score: BUY\ninsights: 🟢 Strong margin of safety\npe_ratio: 7.1\npb_ratio: 0.5\nev_sales: 1.75\n"
)


@pytest.mark.unit
def test_fundamentals_carry_no_model_dcf(mcp):
    def reply(calls):
        out = []
        for tool, _ in calls:
            text = {"get_financial_ratios": BUFFETT,
                    "get_profile": META + "name: Koc\nsector: MALİ KURULUŞLAR\nmarket_cap: 461e9\n"}.get(tool, META + "current_price: 181.9\n")
            out.append(ToolResult(text, False))
        return out

    mcp.reply = reply
    out = bm.get_fundamentals("KCHOL.IS", "2026-12-09")
    for banned in ("485.24", "0.6247", "BUY", "Strong margin", "Intrinsic", "Buffett", "Safety"):
        assert banned not in out
    assert "Owner Earnings (million TRY): 20716" in out and "PE Ratio (TTM): 7.1" in out and "EV / Sales: 1.75" in out
    assert "otomatik DCF çıktısı güvenilir bulunmadığı için verilmedi" in out


# ------------------------------------------------------ consistency rules

PM = "**Rating**: Hold\n\n**Executive Summary**: x\n\n**Price Target**: 485.24\n\n**Time Horizon**: 6 months\n"
TRADER_OK = "**Action**: Hold\n\n**Entry Price**: 182.1\n\n**Stop Loss**: 174.5\n"
REPORT_102306 = {
    "trader_investment_plan": TRADER_OK, "final_trade_decision": PM,
    "fundamentals_report": "## 2) Değerleme Modeli (Borsa MCP DCF)\n- DCF içsel değer: 485,24 TRY, güvenlik marjı %62,5\n",
    "data_coverage": [], "data_notes": [],
}


@pytest.mark.unit
def test_the_102306_report_is_flagged_three_ways_and_the_stop_is_not():
    found = cc.run_checks(REPORT_102306, "KCHOL.IS", "2026-12-09", 182.1)
    text = "\n".join(found)
    assert "%+166 uzakta" in text and "sınır ±%40" in text
    assert "birebir" in text and "485.24" in text
    assert not any("stop" in f.lower() for f in found)
    assert not any("Hold ile hedef fiyat uyumsuz" in f for f in found)   # the broader rule would only repeat the first


@pytest.mark.unit
def test_hold_with_a_target_between_15_and_40_percent_away():
    state = {**REPORT_102306, "final_trade_decision": PM.replace("485.24", "225.0"), "fundamentals_report": ""}
    found = cc.run_checks(state, "KCHOL.IS", "2026-12-09", 182.1)
    assert len(found) == 1 and "Hold ile hedef fiyat uyumsuz" in found[0] and "%+24" in found[0]
    near = {**state, "final_trade_decision": PM.replace("485.24", "195.0")}
    assert cc.run_checks(near, "KCHOL.IS", "2026-12-09", 182.1) == []
    buy = {**state, "final_trade_decision": PM.replace("Hold", "Buy").replace("485.24", "225.0")}
    assert cc.run_checks(buy, "KCHOL.IS", "2026-12-09", 182.1) == []     # the Hold rule is for neutral ratings only


@pytest.mark.unit
def test_a_target_equal_to_an_unrelated_number_is_not_called_a_model_output():
    state = {**REPORT_102306, "final_trade_decision": PM.replace("485.24", "232.5"),
             "fundamentals_report": "52 hafta aralığı: 146 – 232,5 TRY"}
    assert not any("birebir" in f for f in cc.run_checks(state, "KCHOL.IS", "2026-12-09", 182.1))


@pytest.mark.unit
def test_unread_disclosures_are_listed():
    state = {**REPORT_102306, "final_trade_decision": PM.replace("485.24", "190"), "fundamentals_report": "",
             "data_notes": ["KAP bildirimi içeriği okunmadan: Finansal Duran Varlık Edinimi (2026-12-07)", "başka bir not"]}
    found = cc.run_checks(state, "KCHOL.IS", "2026-12-09", 182.1)
    assert found == ["Şu bildirimlerin içeriği okunmadan yorum yapıldı: Finansal Duran Varlık Edinimi (2026-12-07)."]
    assert cc.run_checks({**state, "data_notes": []}, "KCHOL.IS", "2026-12-09", 182.1) == []
