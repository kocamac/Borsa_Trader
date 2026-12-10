"""Veritabanı işi: rapor kaynaklı tablolar, geriye dönük doldurma, yeniden kurulum, sayı ayrıştırma, yeni sayfalar ve CSV'ler."""

import json
import sqlite3
import time
from pathlib import Path

import pytest

from app import dbindex
from app import reports as rp
from app.db import Database

from test_web2 import SAMPLE, GOOD_COV, card, env, make_report, open_client  # noqa: F401

A, B, C = "KCHOL_20261208_100000", "KCHOL_20261209_100000", "THYAO_20261209_110000"


def seed(reports):
    make_report(reports, A.replace("KCHOL", "KCHOL.IS"), card=card(total=40), coverage_rows=GOOD_COV)
    make_report(reports, B.replace("KCHOL", "KCHOL.IS"), card=card(total=44), coverage_rows=GOOD_COV)
    make_report(reports, C.replace("THYAO", "THYAO.IS"), card=None, coverage_rows=GOOD_COV)       # skor kartsız
    return A.replace("KCHOL", "KCHOL.IS"), B.replace("KCHOL", "KCHOL.IS"), C.replace("THYAO", "THYAO.IS")


def count(db, table, where="", params=()):
    return db.one(f"SELECT COUNT(*) n FROM {table} {where}", params)["n"]


# ---------------------------------------------------------------- sayı ayrıştırma
@pytest.mark.parametrize("text,val", [("25,2", 25.2), ("1.234,5", 1234.5), ("%3,75", 3.75), ("1.234.567", 1234567.0), ("-7,1", -7.1),
                                      ("12", 12.0), ("3,5 TL", 3.5), ("12,5%", 12.5)])
def test_turkish_number_parse(text, val):
    assert dbindex.parse_tr_number(text) == val


@pytest.mark.parametrize("text", ["", "yok", "25,2,3", "büyük bir artış", "Hesaplanmadı"])
def test_turkish_number_parse_rejects(text):
    assert dbindex.parse_tr_number(text) is None


def test_label_value():
    assert dbindex.parse_label_value("F/K (TTM): 25,2") == ("F/K (TTM)", 25.2, "25,2")
    assert dbindex.parse_label_value("Temettü Verimi: %3,75")[1] == 3.75
    assert dbindex.parse_label_value("F/K 7,1 cazip görünse de, düşük çarpan") is None        # cümle: atlanır
    assert dbindex.parse_label_value("Not: yok") is None


# ---------------------------------------------------------------- doldurma
def test_backfill_counts_match_files(env):
    cfg, reports, _ = env
    a, b, c = seed(reports)
    app, _client = open_client(cfg)
    db = app.state.db
    rp.scan(db, reports)
    assert count(db, "reports") == 3 and count(db, "reports", "WHERE sc_total IS NOT NULL") == 2
    dims_per_card = len(json.loads((SAMPLE / "scorecard.json").read_text(encoding="utf-8"))["dimensions"])
    assert count(db, "score_dimensions") == 2 * dims_per_card
    assert count(db, "score_dimensions", "WHERE dir=?", (c,)) == 0            # skor kartsız rapor hatasız, boyutsuz
    assert count(db, "report_sections", "WHERE dir=?", (c,)) > 0              # ama bölüm metinleri var
    # kart ile birebir
    sc = json.loads((SAMPLE / "scorecard.json").read_text(encoding="utf-8"))
    for d in sc["dimensions"][:3]:
        row = db.one("SELECT * FROM score_dimensions WHERE dir=? AND key=?", (b, d["key"]))
        assert (row["score"], row["contribution"], row["weight"]) == (d["score"], d["contribution"], d["weight"])
    n_ev = sum(len(d["evidence"]) for d in sc["dimensions"])
    assert count(db, "score_evidence", "WHERE dir=?", (b,)) == n_ev


def test_metrics_only_reliable(env):
    cfg, reports, _ = env
    _, b, _ = seed(reports)
    app, _client = open_client(cfg)
    rp.scan(app.state.db, reports)
    m = dbindex.metrics_of(app.state.db, b)
    assert m["F/K (TTM)"]["value"] == 7.1 and m["F/K (TTM)"]["source"].startswith("kanıt:")
    assert m["Temettü Verimi"]["value"] == 3.75
    assert m["kosu:tokens_in"]["value"] == 178184
    assert m["kapsam:Bilanço"]["value"] == 2
    assert not any("cazip görünse" in k for k in m)                            # cümleden sayı ayıklanmaz


def test_rescan_no_duplicates(env):
    cfg, reports, _ = env
    _, b, _ = seed(reports)
    app, _client = open_client(cfg)
    db = app.state.db
    rp.scan(db, reports)
    before = {t: count(db, t) for t in ("score_dimensions", "score_evidence", "report_sections", "report_metrics")}
    (reports / b / "complete_report.md").touch()
    time.sleep(0.02)
    import os
    os.utime(reports / b / "complete_report.md", (time.time() + 5, time.time() + 5))
    assert rp.scan(db, reports) == 1                                          # yalnız dokunulan yeniden okundu
    assert {t: count(db, t) for t in before} == before
    if db.fts:
        assert count(db, "sections_fts") == count(db, "report_sections")


def test_parse_version_bump_refills(env):
    cfg, reports, _ = env
    seed(reports)
    app, _client = open_client(cfg)
    db = app.state.db
    rp.scan(db, reports)
    db.run("UPDATE reports SET parse_ver=2")                                  # eski sürümden gelen veritabanı
    db.run("DELETE FROM score_dimensions")
    assert rp.scan(db, reports) == 3
    assert count(db, "score_dimensions") > 0


def test_rebuild_from_empty_db(env):
    cfg, reports, _ = env
    seed(reports)
    app, _client = open_client(cfg)
    db = app.state.db
    rp.scan(db, reports)
    snap = {t: [tuple(r) for r in db.all(f"SELECT * FROM {t} ORDER BY 1,2,3")] for t in
            ("score_dimensions", "score_evidence", "report_sections", "report_metrics")}
    fresh = Database(cfg.data_dir / "web" / "bos.sqlite")
    assert count(fresh, "report_sections") == 0
    rp.scan(fresh, reports)
    for t, rows in snap.items():
        assert [tuple(r) for r in fresh.all(f"SELECT * FROM {t} ORDER BY 1,2,3")] == rows, t


def test_removed_report_drops_children(env):
    import shutil
    cfg, reports, _ = env
    _, b, _ = seed(reports)
    app, _client = open_client(cfg)
    db = app.state.db
    rp.scan(db, reports)
    shutil.rmtree(reports / b)
    rp.scan(db, reports)
    for t in ("score_dimensions", "score_evidence", "report_sections", "report_metrics"):
        assert count(db, t, "WHERE dir=?", (b,)) == 0
    if db.fts:
        assert count(db, "sections_fts", "WHERE dir=?", (b,)) == 0


def test_hidden_report_keeps_user_flags_after_rescan(env):
    cfg, reports, _ = env
    a, _, _ = seed(reports)
    app, _client = open_client(cfg)
    db = app.state.db
    rp.scan(db, reports)
    rp.set_hidden(db, a, True)
    db.run("UPDATE reports SET parse_ver=0")
    rp.scan(db, reports)
    assert db.one("SELECT hidden FROM reports WHERE dir=?", (a,))["hidden"] == 1


# ---------------------------------------------------------------- arama
def test_search_finds_and_folds_turkish(env):
    cfg, reports, _ = env
    seed(reports)
    app, _client = open_client(cfg)
    db = app.state.db
    rp.scan(db, reports)
    body = db.one("SELECT body FROM report_sections WHERE section LIKE 'analysts/%' LIMIT 1")["body"]
    word = next(w for w in body.split() if w.isalpha() and len(w) > 5)
    hits = dbindex.search(db, word)
    assert hits and all("<mark>" in str(h["snippet"]) for h in hits)
    assert dbindex.search(db, word.upper() if word.isascii() else word.lower())
    assert dbindex.search(db, "zzzqqqyokboyle") == []


def test_search_like_fallback(env):
    cfg, reports, _ = env
    seed(reports)
    app, _client = open_client(cfg)
    db = app.state.db
    rp.scan(db, reports)
    word = next(w for w in db.one("SELECT body FROM report_sections LIMIT 1")["body"].split() if w.isalpha() and len(w) > 5)
    with_fts = {(h["dir"], h["section"]) for h in dbindex.search(db, word, 500)}
    db.fts = False
    assert {(h["dir"], h["section"]) for h in dbindex.search(db, word, 500)} >= with_fts


# ---------------------------------------------------------------- sayfalar
def test_new_pages_and_csv(env):
    cfg, reports, _ = env
    a, b, c = seed(reports)
    _app, client = open_client(cfg)
    t = client.get("/tablo")
    assert t.status_code == 200 and "KCHOL.IS" in t.text and "THYAO.IS" in t.text and "skor yok" in t.text
    assert "Değerleme" in t.text
    assert client.get("/tablo?sirala=dim:degerleme&yon=azalan&piyasa=bist").status_code == 200
    assert client.get("/tablo?sirala=bozuk;DROP&yon=x").status_code == 200
    assert "THYAO" not in client.get("/tablo?piyasa=us").text
    k = client.get(f"/karsilastir?a={a}&b={b}")
    assert k.status_code == 200 and 'id="dimcmp"' in k.text and 'id="metcmp"' in k.text and "<details" in k.text
    assert 'id="verwarn"' not in k.text
    kw = client.get(f"/karsilastir?a={a}&b={c}")                              # biri skor kartsız: uyarı
    assert kw.status_code == 200 and 'id="verwarn"' in kw.text
    h = client.get("/hisse/KCHOL.IS")
    assert h.status_code == 200 and 'id="dimtable"' in h.text
    ar = client.get("/arsiv?ara=bilanço")
    assert ar.status_code == 200
    assert client.get("/arsiv?ara=zzzqqq").status_code == 200

    csv1 = client.get("/api/tablo.csv")
    assert csv1.status_code == 200 and csv1.content.startswith(b"\xef\xbb\xbf") and b";" in csv1.content
    assert "attachment" in csv1.headers["content-disposition"]
    csv2 = client.get("/api/rapor-verisi.csv")
    lines = csv2.content.decode("utf-8-sig").strip().split("\r\n")
    sc = json.loads((SAMPLE / "scorecard.json").read_text(encoding="utf-8"))
    assert len(lines) == 1 + 2 * len(sc["dimensions"])
    assert ";20,0;" in csv2.content.decode("utf-8-sig")             # ondalık virgül: Türkçe Excel sayı olarak okur


def test_new_pages_require_password(env):
    cfg, reports, _ = env
    seed(reports)
    cfg.password = "pw"
    _app, client = open_client(cfg)
    for p in ("/tablo", "/api/tablo.csv", "/api/rapor-verisi.csv", "/arsiv?ara=x"):
        r = client.get(p, follow_redirects=False)
        assert r.status_code in (303, 401), p


def test_empty_archive_pages(env):
    cfg, _reports, _ = env
    _app, client = open_client(cfg)
    assert client.get("/tablo").status_code == 200
    assert client.get("/api/tablo.csv").status_code == 200
    assert client.get("/api/rapor-verisi.csv").content.startswith(b"\xef\xbb\xbf")
