import json

import pytest

from tradingagents import scorecard as sc

pytestmark = pytest.mark.unit


def raw(scores, evidence="Kapanış 181.70", **extra):
    dims = []
    for k in sc.KEYS:
        s = scores.get(k, 0)
        dims.append({"key": k, "assessable": s is not None, "score": s, "rationale": "r",
                     "evidence": [{"text": evidence, "source": "teknik analist"}] if s is not None else []})
    return {"dimensions": dims, "bull_strength": 3, "bear_strength": 3, "watch_items": ["a"], **extra}


STATE = {"market_report": "Kapanış 181.70 TL", "fundamentals_report": "# Koç Holding A.Ş.\nSector: Conglomerates\n2026Q2",
         "final_trade_decision": "**Rating**: Hold", "data_coverage": [], "consistency_checks": []}


def test_weights_sum_and_scale():
    assert sum(d["weight"] for d in sc.DIMENSIONS.values()) == 100
    assert sc.total_from({k: 2 for k in sc.KEYS})[0] == 100
    assert sc.total_from({k: -2 for k in sc.KEYS})[0] == 0
    assert sc.total_from({k: 0 for k in sc.KEYS})[0] == 50
    assert sc.total_from({k: None for k in sc.KEYS})[0] is None


def test_unassessable_weight_is_redistributed():
    scores = {k: 1 for k in sc.KEYS}
    scores["teknik"] = None
    total, eff = sc.total_from(scores)
    assert "teknik" not in eff and abs(sum(eff.values()) - 100) < 1e-6
    assert total == 75


@pytest.mark.parametrize("total,band", [(100, "Belirgin olumlu"), (71, "Belirgin olumlu"), (70, "Olumlu"), (56, "Olumlu"),
                                        (55, "Nötr"), (45, "Nötr"), (44, "Olumsuz"), (30, "Olumsuz"), (29, "Belirgin olumsuz"), (0, "Belirgin olumsuz")])
def test_band_edges(total, band):
    assert sc.band_for(total) == band


def test_build_and_json_roundtrip(tmp_path):
    card = sc.build(STATE, raw({"degerleme": 2}), ticker="KCHOL.IS", trade_date="2026-12-09")
    assert card["version"] == sc.SCORECARD_VERSION and card["profile"] == "holding"
    assert card["total"] == 60 and card["band"] == "Olumlu"
    sc.write_json(card, tmp_path)
    assert json.loads((tmp_path / "scorecard.json").read_text(encoding="utf-8"))["total"] == 60
    sc.write_json(None, tmp_path)
    assert not (tmp_path / "scorecard.json").exists()


def test_evidence_without_text_unscored_and_unverified_number():
    r = raw({})
    r["dimensions"][0]["evidence"] = []
    card = sc.build(STATE, r, ticker="X.IS", trade_date="2026-12-09")
    assert card["dimensions"][0]["score"] is None
    r2 = raw({}, evidence="Kapanış 999.99")
    card2 = sc.build(STATE, r2, ticker="X.IS", trade_date="2026-12-09")
    assert card2["unverified"] and sc.check_lines(card2)


def test_evidence_number_formats():
    nums = sc._numbers("Piyasa değeri 1.234,5 milyar; oran 12,3; 181.70")
    assert sc.evidence_verified("1234.5", nums) and sc.evidence_verified("181,7", nums)
    assert sc.evidence_verified("yalnız 3 etken, 2026", nums) is None
    assert sc.evidence_verified("77.7", nums) is False


def cov(**over):
    base = {i: {"item": i, "source": "Borsa MCP (x)", "status": "geldi"} for i in sc.CORE_ITEMS}
    for k, v in over.items():
        base[k.replace("_", " ")] = v
    return list(base.values())


def test_confidence_rules():
    assert sc.data_confidence(cov(), [], 0, 60)[0] == "Yüksek"
    prof = {"item": "Şirket profili ve oranlar", "source": "Borsa MCP (yfinance)", "status": "geldi (kısmen)", "missing": ["oranlar"]}
    assert sc.data_confidence([prof] + [r for r in cov() if r["item"] != prof["item"]], [], 0, 60)[0] == "Orta"
    yahoo = {"item": "Şirket profili ve oranlar", "source": "Yahoo", "status": "geldi"}
    assert sc.data_confidence([yahoo], [], 0, 60)[0] == "Orta"
    two = [{"item": "Bilanço", "source": "-", "status": "yok"}, {"item": "Gelir tablosu", "source": "-", "status": "yok"}]
    assert sc.data_confidence(two, [], 0, 60)[0] == "Düşük"
    assert sc.data_confidence(cov(), [], 3, 60)[0] == "Düşük"
    assert sc.data_confidence(cov(), [], 0, 250)[0] == "Düşük"
    assert sc.data_confidence(cov(), [], 0, 150)[0] == "Orta"
    assert sc.data_confidence(cov(), ["a", "b", "c"], 0, 60)[0] == "Orta"


def test_low_confidence_hides_band():
    state = dict(STATE, data_coverage=[{"item": "Bilanço", "source": "-", "status": "yok"}, {"item": "Gelir tablosu", "source": "-", "status": "yok"}])
    card = sc.build(state, raw({}), ticker="X.IS", trade_date="2026-12-09")
    assert card["confidence"] == "Düşük" and card["band_shown"] is None
    assert sc.INSUFFICIENT in sc.as_markdown(card)


def test_agreement_and_decision_conflict():
    assert sc.agreement({"a": 1, "b": 1}, 3, 3)["state"] == "confirming"
    assert sc.agreement({"a": 2, "b": -1}, 3, 3)["state"] == "partial"
    assert sc.agreement({"a": 2, "b": -2}, 3, 3)["state"] == "conflicting"
    assert sc.decision_conflict("Buy", "Olumsuz")
    assert sc.decision_conflict("Sell", "Olumlu")
    assert sc.decision_conflict("Hold", "Belirgin olumlu")
    assert sc.decision_conflict("Hold", "Nötr") is None


def test_statement_age_and_profile():
    from datetime import date
    assert sc.statement_age_days("2026Q2 ve 2025Q4", date(2026, 12, 9)) == 162
    assert sc.detect_profile({"fundamentals_report": "# İş Bankası\nSector: Financial Services"}) == "banka_sigorta"
    assert sc.detect_profile({"fundamentals_report": "# Koç Holding\nSector: Conglomerates"}) == "holding"
    assert sc.detect_profile({"fundamentals_report": "# Ereğli Demir\nSector: Basic Materials"}) == "genel"


def test_markdown_wording_has_no_advice():
    card = sc.build(STATE, raw({"degerleme": 1}), ticker="KCHOL.IS", trade_date="2026-12-09")
    md = sc.as_markdown(card).lower()
    assert "getiri tahmini" in md and "tavsiyesi değildir" in md
    assert not any(w in md.replace("tavsiyesi değildir", "") for w in (" al ", " sat ", "kazandırır"))
    assert sc.as_markdown(None) == ""


def test_no_scorecard_flag_and_usage():
    from tradingagents.default_config import build_default_config
    import os
    os.environ["TRADINGAGENTS_SCORECARD"] = "0"
    try:
        assert build_default_config()["scorecard"] is False
    finally:
        del os.environ["TRADINGAGENTS_SCORECARD"]
    assert sc.usage_block({}) is None
    attached = dict(STATE, scorecard_raw=raw({}), scorecard_usage={"llm_calls": 1, "tokens_in": 5, "tokens_out": 2})
    sc.attach(attached, "KCHOL.IS", "2026-12-09")
    assert sc.usage_block(attached)["tokens_in"] == 5 and attached["scorecard"]["total"] == 50


def test_graph_has_scorecard_node_only_when_enabled():
    from tradingagents.graph.setup import GraphSetup
    import inspect
    assert "scorecard" in inspect.signature(GraphSetup.__init__).parameters


def test_nothing_scored_writes_no_file(tmp_path):
    card = sc.build(STATE, raw({k: None for k in sc.KEYS}), ticker="X.IS", trade_date="2026-12-09")
    assert card["total"] is None
    sc.write_json(card, tmp_path)
    assert not (tmp_path / "scorecard.json").exists()
    assert "oluşturulamadı" in sc.as_markdown(card)
