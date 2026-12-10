import re
import time

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.server import create_app


def client(app):
    c = TestClient(app, base_url="http://127.0.0.1:8080")
    c.__enter__()
    return c


def token(c):
    html = c.get("/").text
    return re.search(r'name="csrf" content="([^"]+)"', html).group(1)


@pytest.fixture
def c(app):
    cl = client(app)
    yield cl
    cl.__exit__(None, None, None)


def post(c, url, body=None, tok=None):
    return c.post(url, json=body or {}, headers={"X-CSRF-Token": tok or token(c)})


def test_pages_render_in_turkish(c):
    for url in ("/", "/arsiv", "/takip", "/sistem"):
        r = c.get(url)
        assert r.status_code == 200 and 'lang="tr"' in r.text, url
        assert "default-src" in r.headers["content-security-policy"]
    assert "Yeni analiz" in c.get("/").text


def test_csrf_required_on_posts(c):
    assert c.post("/api/analiz", json={}).status_code == 403
    assert c.post("/api/analiz", json={}, headers={"X-CSRF-Token": "yanlis"}).status_code == 403
    r = c.post("/api/analiz", json={"code": "X", "market": "us"}, headers={"X-CSRF-Token": token(c), "Origin": "http://evil.example"})
    assert r.status_code == 403


def test_enqueue_view_and_duplicate_flow(c):
    r = post(c, "/api/analiz", {"code": "kchol", "market": "bist"})
    assert r.status_code == 200 and r.json()["ok"]
    job = r.json()["job"]
    assert "KCHOL.IS" in c.get(f"/calisma/{job}").text
    dup = post(c, "/api/analiz", {"code": "KCHOL", "market": "bist"})
    assert dup.status_code == 409 and dup.json()["code"] == "bugun_var"
    assert post(c, "/api/analiz", {"code": "KCHOL", "market": "bist", "force": True}).json()["ok"]


@pytest.mark.parametrize("body", [{"code": "A;B", "market": "us"}, {"code": "KCHOL", "market": "xx"}, {"code": "", "market": "us"},
                                  {"code": "AAPL", "market": "us", "date": "2999-01-01"}, {"code": "AAPL", "market": "us", "options": {"analysts": ["rm"]}}])
def test_bad_input_is_rejected_without_a_job(c, body):
    r = post(c, "/api/analiz", body)
    assert r.status_code in (400, 422) and not r.json()["ok"]


def test_job_runs_to_completion_reconnect_and_report(c, app):
    jid = post(c, "/api/analiz", {"code": "FAKE", "market": "us"}).json()["job"]
    end = time.time() + 20
    while time.time() < end:
        v = c.get(f"/api/isler/{jid}").json()           # sayfa yenilemesi = yeni istek; durum kayıpsız
        if v["status"] == "bitti":
            break
        time.sleep(0.2)
    assert v["status"] == "bitti" and v["report_dir"]
    page = c.get(f"/rapor/{v['report_dir']}")
    assert page.status_code == 200 and "Veri kapsamı" in page.text and "sandbox" in page.text
    body = c.get(f"/rapor/{v['report_dir']}/govde")
    assert body.status_code == 200 and "sandbox" in body.headers["content-security-policy"]
    assert "FAKE" in c.get("/arsiv").text


def test_stop_endpoint(c, app):
    jid = post(c, "/api/analiz", {"code": "SLOWZ", "market": "us"}).json()["job"]
    time.sleep(1.5)
    assert post(c, f"/api/isler/{jid}/durdur").json()["ok"]
    assert c.get(f"/api/isler/{jid}").json()["status"] == "durduruldu"
    assert post(c, f"/api/isler/{jid}/durdur").status_code in (400, 409)


def test_report_files_cannot_escape(c):
    for p in ("/rapor/..%2F..%2Fetc%2Fpasswd/govde", "/rapor/%2e%2e/govde", "/rapor/yok_20260101_000000/govde", "/rapor/%2e%2e%2f/md"):
        assert c.get(p).status_code in (404, 400), p


def test_search_api_and_settings_validation(c, app):
    app.state.store.replace_market("bist", [{"code": "KCHOL", "name": "KOÇ HOLDİNG A.Ş.", "type": "stock"}], 1)
    assert c.get("/api/ara", params={"q": "koc"}).json()["results"][0]["code"] == "KCHOL"
    assert post(c, "/api/ayarlar", {"daily_limit": 0}).status_code == 400
    assert post(c, "/api/ayarlar", {"daily_limit": "x"}).status_code == 400
    assert post(c, "/api/ayarlar", {"daily_limit": 5, "default_analysts": ["bogus"]}).status_code == 400
    assert post(c, "/api/ayarlar", {"daily_limit": 5, "default_analysts": ["market"], "default_model": "economy"}).json()["ok"]
    assert "5 koşu" in c.get("/").text


def test_system_page_never_shows_secrets(cfg):
    cfg.env = {"ANTHROPIC_API_KEY": "sk-ant-SECRETVALUE123", "WEB_PASSWORD": "pw"}
    c = client(create_app(cfg, fetch_text=lambda u: "", mcp_call=lambda t, a: "", background=False))
    html = c.get("/sistem").text
    assert "SECRETVALUE" not in html and "ANTHROPIC_API_KEY" in html and "var" in html


def test_manual_list_update_is_limited_to_once_an_hour(c):
    assert post(c, "/api/liste/guncelle").json()["ok"]
    r = post(c, "/api/liste/guncelle")
    assert r.status_code == 429 and "saatte" in r.json()["message"]


def test_cache_clear_only_matches_the_stock(c, cfg):
    cfg.cache_dir.mkdir(parents=True)
    for n in ("get_news_KCHOL_abc.json", "statements_KCHOL_q.json", "get_news_ISCTR_abc.json", "get_news_KCHOLX_a.json"):
        (cfg.cache_dir / n).write_text("{}")
    assert post(c, "/api/onbellek/temizle", {"code": "kchol"}).json()["deleted"] == 2
    assert sorted(p.name for p in cfg.cache_dir.iterdir()) == ["get_news_ISCTR_abc.json", "get_news_KCHOLX_a.json"]
    assert post(c, "/api/onbellek/temizle", {"code": "../x"}).status_code == 400


def test_hide_and_never_delete(c, app, cfg):
    jid = post(c, "/api/analiz", {"code": "HID", "market": "us"}).json()["job"]
    end = time.time() + 20
    while time.time() < end and c.get(f"/api/isler/{jid}").json()["status"] != "bitti":
        time.sleep(0.2)
    d = c.get(f"/api/isler/{jid}").json()["report_dir"]
    assert post(c, f"/api/rapor/{d}/gizle", {"hidden": True}).json()["ok"]
    assert "HID_" not in c.get("/arsiv").text.replace("HID.", "") or d not in c.get("/arsiv").text
    assert (cfg.reports_dir / d).exists() and d in c.get("/arsiv?gizli=1").text


# ------------------------------------------------------------------ güvenlik
def auth_app(cfg):
    cfg.password = "gizli-parola"
    return client(create_app(cfg, fetch_text=lambda u: "", mcp_call=lambda t, a: "", background=False))


def test_refuses_to_start_on_a_public_bind_without_password(cfg):
    cfg.bind = "0.0.0.0"
    with pytest.raises(SystemExit):
        create_app(cfg, background=False)
    cfg.password = "x"
    create_app(cfg, background=False)                    # parola varsa açılır
    cfg.password, cfg.bind = "", "127.0.0.1"
    create_app(cfg, background=False)


def test_password_gate_login_and_rate_limit(cfg):
    c = auth_app(cfg)
    assert c.get("/", follow_redirects=False).status_code == 303
    assert c.get("/api/ara?q=a").status_code == 401
    assert c.get("/saglik").status_code == 200
    tok = re.search(r'name="csrf" content="([^"]+)"', c.get("/giris").text).group(1)
    h = {"X-CSRF-Token": tok}
    for _ in range(5):
        assert c.post("/api/giris", json={"password": "yanlis"}, headers=h).status_code == 401
    r = c.post("/api/giris", json={"password": "gizli-parola"}, headers=h)
    assert r.status_code == 429 and "sn sonra" in r.json()["message"]          # doğru parola bile bekletilir


def test_password_login_success_sets_a_httponly_session(cfg):
    c = auth_app(cfg)
    tok = re.search(r'name="csrf" content="([^"]+)"', c.get("/giris").text).group(1)
    r = c.post("/api/giris", json={"password": "gizli-parola"}, headers={"X-CSRF-Token": tok})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    assert c.get("/").status_code == 200
    assert "gizli-parola" not in c.get("/").text
