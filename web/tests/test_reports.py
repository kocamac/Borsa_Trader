import shutil
from pathlib import Path

from app import reports as rp
from app.db import Database

SAMPLE = Path(__file__).parent / "fixtures" / "sample_report"


def make(tmp_path):
    root = tmp_path / "reports"
    root.mkdir()
    shutil.copytree(SAMPLE, root / "KCHOL.IS_20261209_105751")
    (root / "not-a-report").mkdir()
    return root, Database(tmp_path / "w.sqlite")


def test_parse_real_report(tmp_path):
    root, _ = make(tmp_path)
    m = rp.parse_report(root / "KCHOL.IS_20261209_105751")
    assert m["ticker"] == "KCHOL.IS" and m["market"] == "bist" and m["analysis_date"] == "2026-12-09"
    assert m["rating"] == "Hold" and rp.rating_group(m["rating"]) == "Tut"
    assert m["target"] == 199.8 and m["stop"] == 175.5
    assert m["created_at"].startswith("2026-12-09T10:57:51")
    assert m["tokens_in"] == 178184 and m["tokens_out"] == 36083 and m["seconds"] == 418.0
    assert m["models"] == "claude-sonnet-5" and m["has_html"] == 1
    assert m["checks_count"] == 0 and m["missing_count"] == 0
    assert m["backup_count"] == 0
    import json
    cov = json.loads(m["coverage"])
    assert len(cov) == 11 and cov[0]["item"] == "Fiyat verisi (OHLCV)" and cov[-1]["item"] == "Tahmin piyasaları"


def test_checks_and_backup_counts_from_markdown():
    md = ("## Kontrol edilecekler\n\nKod tarafından yapılan otomatik kontroller.\n\n- Birinci madde\n- İkinci madde\n\n"
          "## Veri kapsamı\n\n| Veri kalemi | Kaynak | Durum |\n|---|---|---|\n| A | x | geldi |\n| B | y yedeği | geldi (yedek kaynak) |\n"
          "| C | - | yok |\n| D | z | ulaşılamadı |\n\n## I.\n")
    assert rp.parse_checks(md) == ["Birinci madde", "İkinci madde"]
    assert rp.parse_checks("## Kontrol edilecekler\n\nOtomatik kontrollerde işaretlenen madde yok.\n") == []
    assert rp.coverage_counts(rp.parse_coverage(md)) == (1, 2)


def test_scan_indexes_updates_and_drops(tmp_path):
    root, db = make(tmp_path)
    assert rp.scan(db, root) == 1 and rp.scan(db, root) == 0           # değişmeyen yeniden işlenmez
    row = rp.get_report(db, "KCHOL.IS_20261209_105751")
    assert row["rating"] == "Hold" and row["group"] == "Tut"
    rp.set_hidden(db, row["dir"], True)
    assert rp.list_reports(db) == [] and len(rp.list_reports(db, include_hidden=True)) == 1
    shutil.rmtree(root / "KCHOL.IS_20261209_105751")
    rp.scan(db, root)
    assert rp.get_report(db, "KCHOL.IS_20261209_105751") is None


def test_filters_and_sorting(tmp_path):
    root, db = make(tmp_path)
    for name in ("KCHOL.IS_20261201_090000", "NVDA_20261205_090000"):
        shutil.copytree(SAMPLE, root / name)
    rp.scan(db, root)
    assert [r["ticker"] for r in rp.list_reports(db)] == ["KCHOL.IS", "NVDA", "KCHOL.IS"]
    assert [r["ticker"] for r in rp.list_reports(db, market="us")] == ["NVDA"]
    assert len(rp.list_reports(db, ticker="kchol.is")) == 2 and len(rp.list_reports(db, group="Al")) == 0
    assert len(rp.list_reports(db, start="2026-12-02", end="2026-12-06")) == 1
    assert [r["created_at"][:10] for r in rp.list_reports(db, desc=False)][0] == "2026-12-01"
    assert rp.list_reports(db, sort="DROP TABLE reports") != []        # sütun beyaz listede


def test_safe_path_blocks_traversal(tmp_path):
    root, _ = make(tmp_path)
    ok = rp.safe_path(root, "KCHOL.IS_20261209_105751", "complete_report.html")
    assert ok and ok.name == "complete_report.html"
    assert rp.safe_path(root, "KCHOL.IS_20261209_105751", "../../../etc/passwd") is None
    assert rp.safe_path(root, "../reports", "complete_report.html") is None
    assert rp.safe_path(root, "not-a-report", "x") is None
    assert rp.safe_path(root, "KCHOL.IS_20261209_105751", "1_analysts") is None   # klasör değil dosya
    (tmp_path / "secret.txt").write_text("x")
    assert rp.safe_path(root, "KCHOL.IS_20261209_105751", "../../secret.txt") is None
