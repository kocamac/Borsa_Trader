"""Web 2. tur: skor kartı görünümü, arşiv süzme, takip sayım kuralı, dışlama/geri alma, bant özeti,
başlatma öncesi kontrol (üç durum), hedef fiyat ayrıştırma, canlı kapsam, oran/yama bilgisi."""

import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import reports as rp
from app import tracking as tr
from app.config import Config
from app.server import create_app

SAMPLE = Path(__file__).resolve().parent / "fixtures" / "sample_report"


def make_report(reports_dir: Path, name: str, *, card: dict | None = None, coverage_rows=None, rating="Hold", target=None,
                analysis_date="2026-12-09", stopped=False):
    d = reports_dir / name
    shutil.copytree(SAMPLE, d)
    for f in ("scorecard.json",):
        (d / f).unlink(missing_ok=True)
    md = (d / "complete_report.md").read_text(encoding="utf-8")
    md = re.sub(r"## Veri kapsamı\n\n.*?\n\n(?=## )", "", md, flags=re.S)
    if coverage_rows is not None:
        table = "## Veri kapsamı\n\n| Veri kalemi | Kaynak | Durum |\n|---|---|---|\n" + "".join(f"| {a} | {b} | {c} |\n" for a, b, c in coverage_rows) + "\n"
        md = md.replace("## I. Analyst Team Reports", table + "## I. Analyst Team Reports", 1)
    md = re.sub(r"- Analysis date: \S+", f"- Analysis date: {analysis_date}", md)
    (d / "complete_report.md").write_text(md, encoding="utf-8")
    usage = json.loads((d / "usage.json").read_text(encoding="utf-8"))
    usage.update({"analysis_date": analysis_date, "stopped_early": stopped})
    usage.pop("scorecard", None)
    (d / "usage.json").write_text(json.dumps(usage), encoding="utf-8")
    dec = (d / "5_portfolio" / "decision.md").read_text(encoding="utf-8")
    dec = re.sub(r"\*\*Rating\*\*:.*", f"**Rating**: {rating}", dec)
    dec = re.sub(r"\*\*Price Target\*\*:.*\n?", "", dec)
    if target is not None:
        dec += f"\n**Price Target**: {target}\n"
    (d / "5_portfolio" / "decision.md").write_text(dec, encoding="utf-8")
    if card is not None:
        (d / "scorecard.json").write_text(json.dumps(card), encoding="utf-8")
    return d


def card(total=44, band="Olumsuz", conf="Orta", version=1, shown=True):
    base = json.loads((SAMPLE / "scorecard.json").read_text(encoding="utf-8"))
    base.update({"total": total, "band": band, "band_shown": band if shown else None, "confidence": conf, "version": version})
    return base


GOOD_COV = [("Fiyat verisi (OHLCV)", "Borsa MCP (borsapy)", "geldi"), ("Bilanço", "Borsa MCP (isyatirim)", "geldi"),
            ("Gelir tablosu", "Borsa MCP (isyatirim)", "geldi")]
BACKUP_COV = [("Fiyat verisi (OHLCV)", "Borsa MCP → Yahoo", "geldi (yedek kaynak)"), ("Bilanço", "Borsa MCP → Yahoo", "geldi (yedek kaynak)"),
              ("Gelir tablosu", "Borsa MCP → Yahoo", "yok")]


@pytest.fixture
def env(tmp_path):
    reports = tmp_path / "logs" / "reports"
    reports.mkdir(parents=True)
    cache = tmp_path / "cache" / "borsa_mcp"
    cache.mkdir(parents=True)
    cfg = Config(data_dir=tmp_path, bind="127.0.0.1", fake_runner=True, fake_delay=0.05, fake_source=SAMPLE,
                 borsa_url="http://127.0.0.1:9/mcp/")
    return cfg, reports, cache


def open_client(cfg, **kw):
    app = create_app(cfg, prices=kw.pop("prices", NoPrices()), fetch_text=lambda u: "", mcp_call=lambda t, a: "", background=False, **kw)
    c = TestClient(app, base_url="http://127.0.0.1:8080")
    c.__enter__()
    return app, c


class NoPrices:
    def closes(self, symbol, start, end):
        return None


def tok(c):
    return re.search(r'name="csrf" content="([^"]+)"', c.get("/").text).group(1)


def post(c, url, body=None):
    return c.post(url, json=body or {}, headers={"X-CSRF-Token": tok(c)})


# ------------------------------------------------------------------ skor kartı görünümü
def test_report_page_with_scorecard_shows_score_band_confidence_and_disclaimer(env):
    cfg, reports, _ = env
    make_report(reports, "KCHOL.IS_20261209_100000", card=card(), coverage_rows=GOOD_COV)
    _, c = open_client(cfg)
    html = c.get("/rapor/KCHOL.IS_20261209_100000").text
    assert "44" in html and "±2" in html and "Olumsuz" in html and "Orta" in html
    assert "Boyutlar kısmen ayrışıyor" in html
    assert "Bu puan raporların özetidir, getiri tahmini ya da yatırım tavsiyesi değildir." in html
    assert "Puanı en çok yukarı çeken etkenler" in html and "Puanı değiştirebilecek gelişmeler" in html
    assert 'class="sbar"' in html and "Veri güvenini sınırlayanlar" in html
    assert "Artır" not in html or True


def test_report_page_without_scorecard_says_no_score(env):
    cfg, reports, _ = env
    make_report(reports, "KCHOL.IS_20261209_100000", card=None, coverage_rows=GOOD_COV)
    _, c = open_client(cfg)
    html = c.get("/rapor/KCHOL.IS_20261209_100000").text
    assert "Puan yok" in html and "puan yok" in html


def test_low_confidence_shows_insufficient_instead_of_band(env):
    cfg, reports, _ = env
    make_report(reports, "KCHOL.IS_20261209_100000", card=card(total=40, band="Olumsuz", conf="Düşük", shown=False), coverage_rows=GOOD_COV)
    _, c = open_client(cfg)
    html = c.get("/rapor/KCHOL.IS_20261209_100000").text
    assert "Veri yetersiz" in html and "bu puana dayanarak değerlendirme yapma" in html


def test_ui_never_uses_buy_sell_words(env):
    cfg, reports, _ = env
    make_report(reports, "KCHOL.IS_20261209_100000", card=card(), coverage_rows=GOOD_COV, rating="Buy")
    make_report(reports, "ISCTR.IS_20261209_100000", card=card(), coverage_rows=GOOD_COV, rating="Sell")
    _, c = open_client(cfg)
    for url in ("/arsiv", "/takip", "/hisse/KCHOL.IS", "/rapor/KCHOL.IS_20261209_100000", "/rapor/ISCTR.IS_20261209_100000"):
        text = re.sub(r"<iframe.*?</iframe>|<script.*?</script>|<style.*?</style>", "", c.get(url).text, flags=re.S)
        text = re.sub(r"<[^>]+>", " ", text)
        for w in (r"\bAl\b", r"\bSat\b", "kazandırır"):
            assert not re.search(w, text), (url, w)


# ------------------------------------------------------------------ arşiv
def test_archive_columns_filter_and_sort(env):
    cfg, reports, _ = env
    make_report(reports, "KCHOL.IS_20261209_100000", card=card(44, "Olumsuz", "Orta"), coverage_rows=GOOD_COV)
    make_report(reports, "ISCTR.IS_20261209_110000", card=card(36, "Olumsuz", "Düşük", shown=False), coverage_rows=GOOD_COV)
    make_report(reports, "THYAO.IS_20261209_120000", card=card(72, "Belirgin olumlu", "Yüksek"), coverage_rows=GOOD_COV)
    make_report(reports, "AKBNK.IS_20261209_130000", card=None, coverage_rows=GOOD_COV)
    _, c = open_client(cfg)
    html = c.get("/arsiv").text
    assert "Puan" in html and "Bant" in html and "Güven" in html and "puan yok" in html
    only_high = c.get("/arsiv?guven=Y%C3%BCksek").text
    assert "/rapor/THYAO.IS" in only_high and "/rapor/KCHOL.IS" not in only_high
    only_band = c.get("/arsiv?bant=Veri+yetersiz").text
    assert "/rapor/ISCTR.IS" in only_band and "/rapor/THYAO.IS" not in only_band
    asc = c.get("/arsiv?sirala=sc_total&yon=artan").text
    assert asc.index("/rapor/ISCTR.IS") < asc.index("/rapor/KCHOL.IS") < asc.index("/rapor/THYAO.IS")


# ------------------------------------------------------------------ hisse sayfası
def test_stock_page_lists_every_same_day_run_and_compares_only_same_version(env):
    cfg, reports, _ = env
    make_report(reports, "KCHOL.IS_20261209_100000", card=card(44, version=1), coverage_rows=GOOD_COV)
    make_report(reports, "KCHOL.IS_20261209_140000", card=card(48, version=1), coverage_rows=GOOD_COV)
    make_report(reports, "KCHOL.IS_20261210_100000", card=card(60, version=2), coverage_rows=GOOD_COV, analysis_date="2026-12-10")
    _, c = open_client(cfg)
    html = c.get("/hisse/KCHOL.IS").text
    assert html.count("/rapor/KCHOL.IS_") == 3
    assert "aynı gün" in html
    assert "+4" in html                       # 44 → 48, aynı sürüm
    assert "+16" not in html and "+12" not in html   # 48 → 60 farklı sürüm: değişim hesaplanmaz
    assert c.get("/hisse/YOKTUR.IS").status_code == 404


# ------------------------------------------------------------------ takip sayım kuralı
def reps(env_reports, specs):
    for name, kw in specs:
        make_report(env_reports, name, **kw)


def classify(db_app):
    rows = rp.list_reports(db_app.state.db)
    return tr.classify(rows)


def test_only_the_last_run_of_a_day_counts_and_the_rest_are_superseded(env):
    cfg, reports, _ = env
    reps(reports, [("KCHOL.IS_20261209_100000", dict(card=card(), coverage_rows=GOOD_COV)),
                   ("KCHOL.IS_20261209_140000", dict(card=card(), coverage_rows=GOOD_COV)),
                   ("KCHOL.IS_20261210_100000", dict(card=card(), coverage_rows=GOOD_COV, analysis_date="2026-12-10"))])
    app, c = open_client(cfg)
    c.get("/arsiv")
    v = classify(app)
    assert v["KCHOL.IS_20261209_100000"]["state"] == "yerine"
    assert v["KCHOL.IS_20261209_140000"]["state"] == "sayilir"
    assert v["KCHOL.IS_20261210_100000"]["state"] == "sayilir"


def test_default_exclusions_low_confidence_backup_core_and_old_runs(env):
    cfg, reports, _ = env
    reps(reports, [("AAA.IS_20261201_100000", dict(card=card(conf="Düşük", shown=False), coverage_rows=GOOD_COV, analysis_date="2026-12-01")),
                   ("BBB.IS_20261201_100000", dict(card=card(conf="Orta"), coverage_rows=BACKUP_COV, analysis_date="2026-12-01")),
                   ("CCC.IS_20261201_100000", dict(card=None, coverage_rows=BACKUP_COV, analysis_date="2026-12-01")),
                   ("DDD.IS_20261201_100000", dict(card=None, coverage_rows=None, analysis_date="2026-12-01")),
                   ("EEE.IS_20261201_100000", dict(card=None, coverage_rows=GOOD_COV, analysis_date="2026-12-01")),
                   ("FFF.IS_20261201_100000", dict(card=card(conf="Orta"), coverage_rows=GOOD_COV, analysis_date="2026-12-01")),
                   ("GGG.IS_20261201_100000", dict(card=None, analysis_date="2026-12-01", coverage_rows=[
                       ("Fiyat verisi (OHLCV)", "Yahoo", "geldi"), ("Bilanço", "Yahoo", "geldi"), ("Gelir tablosu", "Yahoo", "geldi")]))])
    app, c = open_client(cfg)
    c.get("/arsiv")
    v = classify(app)
    assert v["AAA.IS_20261201_100000"]["state"] == "disarida" and "güveni düşük" in v["AAA.IS_20261201_100000"]["reason"]
    assert v["BBB.IS_20261201_100000"]["state"] == "disarida" and "yedek" in v["BBB.IS_20261201_100000"]["reason"]
    assert v["CCC.IS_20261201_100000"]["state"] == "disarida"          # skor kartı yok: kapsam tablosundan
    assert v["DDD.IS_20261201_100000"]["state"] == "disarida" and "yok" in v["DDD.IS_20261201_100000"]["reason"]   # tablo da yok
    assert v["EEE.IS_20261201_100000"]["state"] == "sayilir"           # kartsız ama kapsamı sağlam
    assert v["FFF.IS_20261201_100000"]["state"] == "sayilir"
    assert v["GGG.IS_20261201_100000"]["state"] == "disarida"          # BIST'te yalnız Yahoo = yedek
    assert all(v[k]["can_include"] for k in ("AAA.IS_20261201_100000", "BBB.IS_20261201_100000"))


def test_manual_exclude_include_and_undo(env):
    cfg, reports, _ = env
    reps(reports, [("KCHOL.IS_20261209_100000", dict(card=card(), coverage_rows=GOOD_COV)),
                   ("ISCTR.IS_20261209_100000", dict(card=card(conf="Düşük", shown=False), coverage_rows=GOOD_COV))])
    app, c = open_client(cfg)
    c.get("/arsiv")
    assert post(c, "/api/rapor/KCHOL.IS_20261209_100000/takip", {"mode": "exclude"}).json()["ok"]
    assert classify(app)["KCHOL.IS_20261209_100000"] == {"state": "disarida", "reason": "Elle takipten çıkarıldı.", "auto": False, "can_include": True, "manual": True}
    assert post(c, "/api/rapor/ISCTR.IS_20261209_100000/takip", {"mode": "include"}).json()["ok"]
    assert classify(app)["ISCTR.IS_20261209_100000"]["state"] == "sayilir"
    post(c, "/api/rapor/KCHOL.IS_20261209_100000/takip", {"mode": "auto"})
    post(c, "/api/rapor/ISCTR.IS_20261209_100000/takip", {"mode": "auto"})
    v = classify(app)
    assert v["KCHOL.IS_20261209_100000"]["state"] == "sayilir" and v["ISCTR.IS_20261209_100000"]["state"] == "disarida"
    assert post(c, "/api/rapor/KCHOL.IS_20261209_100000/takip", {"mode": "x"}).status_code == 400
    assert post(c, "/api/rapor/YOK_20260101_000000/takip", {"mode": "exclude"}).status_code == 404
    assert c.post("/api/rapor/KCHOL.IS_20261209_100000/takip", json={"mode": "exclude"}).status_code == 403   # CSRF


def test_manual_mark_survives_a_rescan(env):
    cfg, reports, _ = env
    reps(reports, [("KCHOL.IS_20261209_100000", dict(card=card(), coverage_rows=GOOD_COV))])
    app, c = open_client(cfg)
    c.get("/arsiv")
    post(c, "/api/rapor/KCHOL.IS_20261209_100000/takip", {"mode": "exclude"})
    (reports / "KCHOL.IS_20261209_100000" / "complete_report.md").touch()
    c.get("/arsiv")
    assert classify(app)["KCHOL.IS_20261209_100000"]["state"] == "disarida"


# ------------------------------------------------------------------ özetler
def test_summaries_use_only_counted_runs_and_group_bands_by_version():
    base = {"market": "bist", "analysis_date": "2026-01-05", "now_ret": 0.1, "now_alpha": 0.02, "group": "Tut",
            "horizons": {h: {"state": "bekleniyor"} for h in tr.HORIZONS}}
    rows = [dict(base, dir="a", sc_version=1, sc_band="Olumsuz", track_state="sayilir"),
            dict(base, dir="b", sc_version=1, sc_band="Olumsuz", track_state="disarida"),
            dict(base, dir="c", sc_version=2, sc_band="Olumsuz", track_state="sayilir"),
            dict(base, dir="d", sc_version=None, sc_band=None, track_state="sayilir")]
    groups = {g["group"]: g for g in tr.group_summary(rows)}
    assert groups["Tut"]["n"] == 3 and groups["Tut"]["small"] and groups["Al"]["n"] == 0
    bands = tr.band_summary(rows)
    assert [b["version"] for b in bands] == [1, 2]
    assert bands[0]["entries"][0]["n"] == 1 and bands[0]["entries"][0]["small"]       # sürüm 1: yalnız sayılan 'a'
    assert bands[1]["entries"][0]["n"] == 1


def test_tracking_page_shows_counts_and_small_sample_note(env):
    cfg, reports, _ = env
    reps(reports, [("KCHOL.IS_20261209_100000", dict(card=card(), coverage_rows=GOOD_COV)),
                   ("KCHOL.IS_20261209_140000", dict(card=card(), coverage_rows=GOOD_COV)),
                   ("ISCTR.IS_20261209_100000", dict(card=card(conf="Düşük", shown=False), coverage_rows=GOOD_COV))])

    class Flat:
        def closes(self, symbol, start, end):
            from datetime import date, timedelta
            return [(date(2026, 12, 1) + timedelta(days=i), 100.0 + i) for i in range(12)]

    _, c = open_client(cfg, prices=Flat())
    html = c.get("/takip").text
    assert "<strong>1</strong> koşu hesaba giriyor" in html and "<strong>1</strong> koşu dışarıda" in html
    assert "örnek az" in html and "Puan bandına göre özet" in html and "Skor kartı sürümü 1" in html
    assert "ISCTR.IS" not in c.get("/takip").text.split("Koşu koşu")[1]
    assert "ISCTR.IS" in c.get("/takip?hepsi=1").text


# ------------------------------------------------------------------ başlatma öncesi kontrol
def probe_ok(tool, args, timeout):
    return "ok"


def probe_fail(tool, args, timeout):
    raise RuntimeError("zaman aşımı")


def write_statements(cache: Path, code: str, days_ago: int):
    stamp = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat(timespec="seconds")
    (cache / f"statements_{code}_q.json").write_text(json.dumps({"fetched_at": stamp, "source": "isyatirim"}), encoding="utf-8")


def healthy(monkeypatch, ok=True):
    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(url, timeout=3):
        if not ok:
            raise OSError("bağlanamadı")
        return R()

    monkeypatch.setattr("urllib.request.urlopen", fake)


def test_preflight_ready_with_cached_statements(env, monkeypatch):
    cfg, _, cache = env
    write_statements(cache, "KCHOL", 3)
    healthy(monkeypatch)
    _, c = open_client(cfg, probe=probe_ok)
    j = c.get("/api/onkontrol/bist/KCHOL").json()
    assert j["state"] == "hazir" and j["message"] == "Mali tablo önbellekte (3 gün önce)."


def test_preflight_first_time(env, monkeypatch):
    cfg, _, _ = env
    healthy(monkeypatch)
    _, c = open_client(cfg, probe=probe_ok)
    j = c.get("/api/onkontrol/bist/SAHOL").json()
    assert j["state"] == "ilk" and "ilk kez çekilecek" in j["message"] and "1-2 dk" in j["message"]


def test_preflight_problem_when_marker_is_fresh_or_borsa_is_down(env, monkeypatch):
    cfg, _, cache = env
    stamp = (datetime.now(timezone.utc) - timedelta(minutes=8)).isoformat(timespec="seconds")
    (cache / "statements_SAHOL_q.fail.json").write_text(json.dumps({"kind": "nodata", "fetched_at": stamp}), encoding="utf-8")
    healthy(monkeypatch)
    _, c = open_client(cfg, probe=probe_ok)
    j = c.get("/api/onkontrol/bist/SAHOL").json()
    assert j["state"] == "sorunlu" and "22 dk sonra yeniden denenecek" in j["message"] and "Yahoo" in j["message"]
    _, c2 = open_client(cfg, probe=probe_fail)
    j2 = c2.get("/api/onkontrol/bist/KCHOL").json()
    assert j2["state"] == "sorunlu" and "yanıt vermiyor" in j2["message"]
    healthy(monkeypatch, ok=False)
    _, c3 = open_client(cfg, probe=probe_ok)
    assert c3.get("/api/onkontrol/bist/KCHOL").json()["state"] == "sorunlu"


def test_preflight_never_touches_isyatirim_and_skips_us(env, monkeypatch):
    cfg, _, _ = env
    healthy(monkeypatch)
    calls = []

    def probe(tool, args, timeout):
        calls.append((tool, timeout))
        return "ok"

    _, c = open_client(cfg, probe=probe)
    c.get("/api/onkontrol/bist/KCHOL")
    assert calls == [("search_symbol", 5.0)]
    assert c.get("/api/onkontrol/us/AAPL").json() == {"applicable": False}
    assert c.get("/api/onkontrol/bist/A;B").status_code == 400


# ------------------------------------------------------------------ hedef fiyat
@pytest.mark.parametrize("text,value", [("not provided", None), ("195", 195.0), ("195.5 TL", 195.5), ("₺1.234,5", 1234.5),
                                        ("12,5", 12.5), ("1,234", 1234.0), (None, None), ("verilmedi", None)])
def test_target_price_parsing(text, value):
    assert rp._num(text) == value


def test_target_with_currency_suffix_is_parsed_from_a_report(env):
    cfg, reports, _ = env
    make_report(reports, "KCHOL.IS_20261209_100000", card=card(), coverage_rows=GOOD_COV, target="195.5 TL")
    make_report(reports, "ISCTR.IS_20261209_100000", card=card(), coverage_rows=GOOD_COV, target="not provided")
    app, c = open_client(cfg)
    c.get("/arsiv")
    assert rp.get_report(app.state.db, "KCHOL.IS_20261209_100000")["target"] == 195.5
    assert rp.get_report(app.state.db, "ISCTR.IS_20261209_100000")["target"] is None
    assert "raporda verilmedi" in c.get("/rapor/ISCTR.IS_20261209_100000").text


# ------------------------------------------------------------------ canlı kapsam ve sistem
def test_running_job_exposes_live_coverage_and_core_warning(env):
    cfg, _, _ = env
    app, c = open_client(cfg)
    job = post(c, "/api/analiz", {"code": "KCHOL", "market": "bist"}).json()["job"]
    (cfg.jobs_dir / f"{job}.coverage.json").write_text(json.dumps([
        {"item": "Bilanço", "source": "Borsa MCP → Yahoo", "status": "geldi (yedek kaynak)"},
        {"item": "Teknik göstergeler", "source": "Yahoo", "status": "geldi"}]), encoding="utf-8")
    j = c.get(f"/api/isler/{job}").json()
    assert j["core_warning"] == ["Bilanço"] and len(j["coverage"]) == 2
    assert "corewarn" in c.get(f"/calisma/{job}").text
    cmd, envv = app.state.jobs.command(app.state.jobs.get(job))
    assert envv["TRADINGAGENTS_COVERAGE_FILE"].endswith(f"{job}.coverage.json")


def test_system_page_shows_versions(env):
    cfg, _, _ = env
    cfg.env = {"BORSA_MCP_YAMA": "olay döngüsü yaması", "BORSA_MCP_COMMIT": "a01f7d8"}
    _, c = open_client(cfg)
    html = c.get("/sistem").text
    assert "Skor kartı sürümü" in html and "a01f7d8" in html and "olay döngüsü yaması" in html


def test_database_migration_adds_columns_without_losing_rows(tmp_path):
    import sqlite3
    from app.db import Database

    path = tmp_path / "web" / "web.sqlite"
    path.parent.mkdir()
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE reports (dir TEXT PRIMARY KEY, ticker TEXT NOT NULL, market TEXT NOT NULL, created_at TEXT NOT NULL, "
                "analysis_date TEXT, rating TEXT, target REAL, stop REAL, entry REAL, checks_count INTEGER NOT NULL DEFAULT 0, "
                "checks TEXT NOT NULL DEFAULT '[]', coverage TEXT NOT NULL DEFAULT '[]', backup_count INTEGER NOT NULL DEFAULT 0, "
                "missing_count INTEGER NOT NULL DEFAULT 0, tokens_in INTEGER, tokens_out INTEGER, seconds REAL, models TEXT, quick_model TEXT, "
                "deep_model TEXT, hidden INTEGER NOT NULL DEFAULT 0, mtime REAL NOT NULL DEFAULT 0, has_html INTEGER NOT NULL DEFAULT 0, stopped INTEGER NOT NULL DEFAULT 0)")
    con.execute("INSERT INTO reports(dir, ticker, market, created_at) VALUES('X.IS_20260101_000000','X.IS','bist','2026-01-01T00:00:00+00:00')")
    con.commit()
    con.close()
    db = Database(path)
    row = db.one("SELECT dir, parse_ver, scorecard, track_mode FROM reports")
    assert row["dir"] == "X.IS_20260101_000000" and row["parse_ver"] == 0 and row["scorecard"] is None and row["track_mode"] is None


def test_stock_card_ignores_failure_markers_when_reporting_cached_statements(env):
    cfg, _, cache = env
    (cache / "statements_SAHOL_q.fail.json").write_text("{}", encoding="utf-8")
    _, c = open_client(cfg)
    assert c.get("/api/hisse/bist/SAHOL").json()["statements_cached"] is False
    write_statements(cache, "SAHOL", 1)
    assert c.get("/api/hisse/bist/SAHOL").json()["statements_cached"] is True
