"""Consistency checks done by code after a run (they flag, never change the decision).

The stop-loss example is the one in the 081626 KCHOL.IS report: price 182, a Buy/Hold with a stop at 190.
"""

import pytest

from tradingagents import consistency as cc

TRADER_BAD = (
    "**Action**: Hold\n\n**Reasoning**: wait.\n\n**Entry Price**: 188.0\n\n**Stop Loss**: 190.0\n\n"
    "**Position Sizing**: 3%\n\nFINAL TRANSACTION PROPOSAL: **HOLD**"
)
STATE = {
    "trade_date": "2026-12-09",
    "trader_investment_plan": TRADER_BAD,
    "final_trade_decision": "**Rating**: Hold\n\n**Executive Summary**: x\n\n**Investment Thesis**: y\n\n"
                            "**Price Target**: not provided\n\n**Time Horizon**: not provided",
    "market_report": "Fiyat 182,30; SMA-200 200,26.",
    "data_coverage": [],
}


def _state(**kw):
    return {**STATE, **kw}


# -------------------------------------------------------- stop and target

@pytest.mark.unit
def test_stop_above_the_price_on_a_hold_is_flagged():
    found = cc.run_checks(STATE, "KCHOL.IS", "2026-12-09", price=182.3)
    assert any("stop-loss (190) güncel fiyata (182.3)" in f and "altında olmalı" in f for f in found)
    assert any("giriş fiyatına (188)" in f for f in found)          # stop above the entry as well


@pytest.mark.unit
def test_a_sensible_buy_stop_is_not_flagged():
    plan = TRADER_BAD.replace("Hold", "Buy").replace("190.0", "172.0").replace("HOLD", "BUY")
    assert cc.run_checks(_state(trader_investment_plan=plan), "KCHOL.IS", "2026-12-09", price=182.3) == []


@pytest.mark.unit
def test_for_a_sell_the_stop_belongs_above_the_price():
    sell = "**Action**: Sell\n\n**Entry Price**: 182.0\n\n**Stop Loss**: 170.0\n"
    found = cc.run_checks(_state(trader_investment_plan=sell), "KCHOL.IS", "2026-12-09", price=182.3)
    assert len(found) == 2 and all("satış için stop" in f for f in found)
    ok = sell.replace("170.0", "195.0")
    assert cc.run_checks(_state(trader_investment_plan=ok), "KCHOL.IS", "2026-12-09", price=182.3) == []


@pytest.mark.unit
def test_levels_that_are_not_plain_numbers_are_not_checked():
    for stop in ("not provided", "%5", "170-175", "yaklaşık 190"):
        plan = f"**Action**: Buy\n\n**Entry Price**: not provided\n\n**Stop Loss**: {stop}\n"
        assert cc.run_checks(_state(trader_investment_plan=plan), "KCHOL.IS", "2026-12-09", price=182.3) == []
    prose = "Aksiyon Al. Stop-loss 190 TL civarı olsun."          # free text is never mined
    assert cc.run_checks(_state(trader_investment_plan=prose), "KCHOL.IS", "2026-12-09", price=182.3) == []


@pytest.mark.unit
def test_target_against_the_rating():
    def pm(rating, target):
        return f"**Rating**: {rating}\n\n**Price Target**: {target}\n"

    buy_low = cc.run_checks(_state(trader_investment_plan="", final_trade_decision=pm("Buy", "170.0")), "X.IS", "2026-12-09", 182.3)
    assert len([f for f in buy_low if "hedef fiyat (170)" in f]) == 1
    sell_high = cc.run_checks(_state(trader_investment_plan="", final_trade_decision=pm("Underweight", "210")), "X.IS", "2026-12-09", 182.3)
    assert len([f for f in sell_high if "hedef fiyat (210)" in f]) == 1
    fine = cc.run_checks(_state(trader_investment_plan="", final_trade_decision=pm("Overweight", "215")), "X.IS", "2026-12-09", 182.3)
    assert not [f for f in fine if "hedef" in f]
    hold = cc.run_checks(_state(trader_investment_plan="", final_trade_decision=pm("Hold", "170")), "X.IS", "2026-12-09", 182.3)
    assert not [f for f in hold if "hedef" in f]


@pytest.mark.unit
def test_without_a_price_only_the_entry_comparison_runs():
    found = cc.run_checks(STATE, "KCHOL.IS", "2026-12-09", price=None)
    assert len(found) == 1 and "giriş fiyatına" in found[0]


@pytest.mark.unit
def test_last_close_is_read_from_the_csv_header():
    text = "# Stock data for KCHOL.IS | kaynak: Borsa MCP (borsapy)\n# Total records: 2\n\nDate,Open,High,Low,Close,Volume\n2026-12-08,180,184,179,182.3,100\n2026-12-09,182,185,181,183.1,90\n"
    assert cc.last_close(text) == 183.1
    yahoo = "Date,Open,High,Low,Close,Adj Close,Volume\n2026-12-08,1,2,0.5,1.5,1.5,10\n"
    assert cc.last_close(yahoo) == 1.5
    assert cc.last_close("NO_DATA_AVAILABLE: x") is None and cc.last_close("") is None


# -------------------------------------------------------------- coverage

def _row(item, source, status):
    return {"item": item, "source": source, "status": status}


@pytest.mark.unit
def test_core_items_from_a_backup_or_missing_are_flagged():
    coverage = [
        _row("Fiyat verisi (OHLCV)", "Borsa MCP (borsapy)", "geldi"),
        _row("Bilanço", "Borsa MCP (yfinance yedeği)", "geldi (yedek kaynak)"),
        _row("Gelir tablosu", "Yahoo", "geldi"),
        _row("Nakit akışı", "Borsa MCP → Yahoo", "ulaşılamadı"),
        _row("Teknik göstergeler", "Yahoo", "geldi"),
    ]
    found = cc.run_checks(_state(trader_investment_plan="", data_coverage=coverage), "KCHOL.IS", "2026-12-09")
    text = "\n".join(found)
    assert "Bilanço: yedek kaynaktan geldi" in text
    assert "Gelir tablosu: Borsa MCP yerine Yahoo" in text
    assert "Nakit akışı: veri gelmedi" in text
    assert "Fiyat verisi" not in text and "Teknik" not in text


@pytest.mark.unit
def test_yahoo_is_normal_for_a_non_bist_symbol():
    coverage = [_row("Bilanço", "EDGAR", "geldi"), _row("Gelir tablosu", "Yahoo", "geldi")]
    assert cc.run_checks(_state(trader_investment_plan="", data_coverage=coverage), "NVDA", "2026-12-09") == []


@pytest.mark.unit
def test_macro_without_data_is_flagged():
    coverage = [_row("Makro göstergeler", "FRED", "ulaşılamadı")]
    found = cc.run_checks(_state(trader_investment_plan="", data_coverage=coverage), "KCHOL.IS", "2026-12-09")
    assert found == ["Makro bölümü veri olmadan yazıldı (makro göstergeler alınamadı); oradaki faiz/enflasyon/kur yorumlarına güvenme."]
    ok = [_row("Makro göstergeler", "Borsa MCP", "geldi")]
    assert cc.run_checks(_state(trader_investment_plan="", data_coverage=ok), "KCHOL.IS", "2026-12-09") == []


# ------------------------------------------------------------ future dates

@pytest.mark.unit
def test_a_later_date_stated_as_data_is_flagged():
    state = _state(trader_investment_plan="", news_report="Şirket 26 Aralık 2026 tarihinde ortaklık payını sattı.\nAyrıca 2026-12-31 verisi gösterildi.")
    found = cc.run_checks(state, "KCHOL.IS", "2026-12-09")
    assert len(found) == 2
    assert "News Analyst" in found[0] and "2026-12-26" in found[0] and "2026-12-31" in found[1]


@pytest.mark.unit
@pytest.mark.parametrize("sentence", [
    "Genel kurul 15 Mart 2027 tarihinde yapılacak.",
    "Hedef tarih 31 Aralık 2027, hedef fiyat 215.",
    "The next earnings call is scheduled for 15 February 2027.",
    "Bilanço 2027-03-10 tarihinde açıklanacak.",
    "Temettü ödemesi 20 Aralık 2026.",
])
def test_scheduled_events_and_targets_are_not_flagged(sentence):
    assert cc.run_checks(_state(trader_investment_plan="", news_report=sentence), "KCHOL.IS", "2026-12-09") == []


@pytest.mark.unit
@pytest.mark.parametrize("sentence", [
    "Fiyat 9 Aralık 2026 itibarıyla 182,3 TL.",       # the analysis date itself
    "Son bilanço 30 Eylül 2026 dönemine ait.",         # past
    "26 Aralık'a kadar ek bilgi gelebilir.",           # no year: not an explicit pattern
    "Sürüm 2027.5.1 yayımlandı.",                      # not a date
    "Tarih 31 Şubat 2027 geçersiz.",                   # impossible date
])
def test_ordinary_dates_do_not_raise_false_alarms(sentence):
    assert cc.run_checks(_state(trader_investment_plan="", news_report=sentence), "KCHOL.IS", "2026-12-09") == []


@pytest.mark.unit
def test_future_date_findings_are_capped():
    text = "\n".join(f"Olay {d} Ocak 2030 tarihinde oldu." for d in range(1, 12))
    assert len(cc.run_checks(_state(trader_investment_plan="", news_report=text), "KCHOL.IS", "2026-12-09")) == 5


# ----------------------------------------------------------------- report

@pytest.mark.unit
def test_markdown_box():
    assert cc.as_markdown(None) == ""
    assert "işaretlenen madde yok" in cc.as_markdown([])
    box = cc.as_markdown(["bir", "iki"])
    assert box.startswith("## Kontrol edilecekler") and "- bir\n- iki" in box and "karar değiştirilmedi" in box


@pytest.mark.unit
def test_report_has_the_box_in_markdown_and_html(tmp_path):
    from tradingagents.reporting import write_report_tree

    state = _state(consistency_checks=["Trader 'hold' derken stop-loss (190) güncel fiyata (182.3) eşit ya da ondan yüksek."])
    md = write_report_tree(state, "KCHOL.IS", tmp_path).read_text(encoding="utf-8")
    assert "## Kontrol edilecekler" in md and "stop-loss (190)" in md
    assert md.index("## Kontrol edilecekler") < md.index("## I. Analyst Team Reports")
    page = (tmp_path / "complete_report.html").read_text(encoding="utf-8")
    assert 'class="checks flagged"' in page and "stop-loss (190)" in page
    clean = write_report_tree(_state(consistency_checks=[]), "KCHOL.IS", tmp_path / "b").read_text(encoding="utf-8")
    assert "işaretlenen madde yok" in clean
    legacy = write_report_tree(_state(), "KCHOL.IS", tmp_path / "c").read_text(encoding="utf-8")
    assert "Kontrol edilecekler" not in legacy       # a state from before the checks existed


@pytest.mark.unit
def test_data_monitor_remembers_the_last_close():
    from langchain_core.messages import ToolMessage

    from cli.guards import DataMonitor

    monitor = DataMonitor(["market"])
    csv_text = "# h\n\nDate,Open,High,Low,Close,Volume\n2026-12-08,1,2,0.5,1.5,10\n2026-12-09,1,2,0.5,1.7,10\n"
    monitor.observe(ToolMessage(content=csv_text, name="get_stock_data", tool_call_id="1"))
    assert monitor.last_close == 1.7
    monitor.observe(ToolMessage(content="NO_DATA_AVAILABLE: x", name="get_stock_data", tool_call_id="2"))
    assert monitor.last_close == 1.7
