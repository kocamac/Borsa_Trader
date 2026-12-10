"""FastAPI uygulaması: sayfalar (sunucu tarafında üretilen HTML) ve küçük bir JSON API."""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

import csv
import io

from . import dbindex
from . import reports as reports_mod
from . import textutil, tracking
from .config import Config, check_bind, from_env, keys_present
from .db import Database
from .jobs import ANALYSTS, MODELS, STAGES, JobError, JobManager, validate_ticker
from .prices import VendorPrices
from .security import Sessions, csrf_ok
from .symbols import CODE_RE, SymbolStore, analysis_symbol, split_symbol

BASE = Path(__file__).resolve().parent
COOKIE = "bt_sid"
REPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"
PAGE_CSP = "default-src 'self'; img-src 'self' data:; frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'"
GROUP_LABEL = reports_mod.GROUP_LABEL
# Arayüz "al/sat" demez: derece adı yön olarak yazılır (Buy → Artır, Sell → Azalt).
RATING_TR = {"buy": "Artır", "overweight": "Ağırlık artır", "hold": "Tut", "neutral": "Tut", "underweight": "Ağırlık azalt", "sell": "Azalt"}
CORE_WATCH = ("Fiyat verisi (OHLCV)", "Şirket profili ve oranlar", "Bilanço", "Gelir tablosu", "Nakit akışı")
STATUS_TR = {"sirada": "Sırada", "calisiyor": "Çalışıyor", "bitti": "Bitti", "durduruldu": "Durduruldu", "hata": "Hata"}


def default_fetch_text(url: str) -> str:
    import requests

    try:
        from tradingagents.dataflows.vendors.sec_edgar import _user_agent
        ua = _user_agent()
    except Exception:                                   # noqa: BLE001
        ua = "Borsa_Trader-web (kisisel kullanim; contact@example.com)"
    r = requests.get(url, headers={"User-Agent": ua}, timeout=60)
    r.raise_for_status()
    return r.text


def default_mcp_call(tool: str, args: dict) -> str:
    from tradingagents.dataflows.vendors import borsa_mcp as b

    res = b.call_tools([(tool, args)], timeout=120)[0]
    if res.is_error:
        raise RuntimeError(res.text[:200])
    return res.text


def _templates() -> Environment:
    env = Environment(loader=FileSystemLoader(str(BASE / "templates")), autoescape=select_autoescape(["html"]))
    env.filters.update({
        "num": textutil.tr_number, "pct": textutil.tr_pct, "int": textutil.tr_int, "date": textutil.tr_date,
        "dt": textutil.tr_datetime, "dur": textutil.tr_duration,
        "rating": lambda r: RATING_TR.get((r or "").strip().lower(), r or "–"),
        "glabel": lambda g: GROUP_LABEL.get(g, g or "–"),
    })
    return env


def default_probe(tool: str, args: dict, timeout: float) -> str:
    """Başlatma öncesi hafif canlı yoklama: tek çağrı, kısa süre; hata fırlatır."""
    from tradingagents.dataflows.vendors import borsa_mcp as b

    res = b.call_tools([(tool, args)], timeout=timeout)[0]
    if res.is_error:
        raise RuntimeError(res.text[:200])
    return res.text


def create_app(cfg: Config | None = None, prices=None, fetch_text=None, mcp_call=None, background: bool = True,
               probe=None) -> FastAPI:
    cfg = cfg or from_env()
    check_bind(cfg)
    db = Database(cfg.db_path)
    store = SymbolStore(db)
    sessions = Sessions(cfg.password)
    env = _templates()
    price_provider = prices or VendorPrices(db)
    fetch_text = fetch_text or default_fetch_text
    mcp_call = mcp_call or default_mcp_call
    probe = probe or default_probe

    def finished(job):
        reports_mod.scan(db, cfg.reports_dir)

    jobs = JobManager(cfg, db, on_finish=finished)
    app = FastAPI(title="Borsa_Trader", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")
    app.state.cfg, app.state.db, app.state.store, app.state.jobs, app.state.sessions = cfg, db, store, jobs, sessions
    lock = threading.Lock()

    # ------------------------------------------------------------ yardımcılar
    def update_lists(markets=("bist", "us")) -> list[dict]:
        with lock:
            out = []
            if "bist" in markets:
                out.append(store.update_bist(mcp_call))
            if "us" in markets:
                out.append(store.update_us(fetch_text))
            return out

    app.state.update_lists = update_lists

    def scheduler():
        time.sleep(2)
        try:
            stale = [m for m in ("bist", "us") if store.is_stale(m)]
            if stale:
                update_lists(stale)
        except Exception as exc:                        # noqa: BLE001
            print(f"[web] liste güncellemesi başarısız: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
        while True:
            time.sleep(1800)
            try:
                now = datetime.now(timezone.utc).astimezone(textutil.ISTANBUL)
                marker = f"{now:%Y-%m}"
                if now.day == 1 and now.hour >= 3 and db.get_setting("symbols_auto_month") != marker:
                    db.set_setting("symbols_auto_month", marker)
                    update_lists()
            except Exception:                           # noqa: BLE001
                pass

    @app.on_event("startup")
    def _startup():
        reports_mod.scan(db, cfg.reports_dir)
        jobs.start()
        if background:
            threading.Thread(target=scheduler, name="symbols", daemon=True).start()

    @app.on_event("shutdown")
    def _shutdown():
        jobs.shutdown()

    def session_for(request: Request):
        sid = request.cookies.get(COOKIE)
        sess = sessions.get(sid)
        return sid, sess

    def render(request: Request, name: str, sess: dict, status: int = 200, **ctx) -> HTMLResponse:
        tpl = env.get_template(name)
        page = tpl.render(csrf=sess["csrf"], password_on=bool(cfg.password), nav=name.split(".")[0], request_path=request.url.path,
                          counts=store.counts(), **ctx)
        resp = HTMLResponse(page, status_code=status)
        resp.headers["Content-Security-Policy"] = PAGE_CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def json_error(code: str, message: str, status: int = 400) -> JSONResponse:
        return JSONResponse({"ok": False, "code": code, "message": message}, status_code=status)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        sid, sess = session_for(request)
        fresh_cookie = None
        if sess is None:
            sid, sess = sessions.new(authed=not cfg.password)
            fresh_cookie = sid
        request.state.sess, request.state.sid = sess, sid
        public = path in ("/giris", "/api/giris", "/saglik") or path.startswith("/static/")
        if not sess["authed"] and not public:
            resp = JSONResponse({"ok": False, "code": "giris", "message": "Giriş gerekli."}, status_code=401) \
                if path.startswith("/api/") else RedirectResponse("/giris", status_code=303)
        else:
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                origin = request.headers.get("origin")
                host = request.headers.get("host", "")
                bad_origin = bool(origin) and re.sub(r"^https?://", "", origin) != host
                token = request.headers.get("x-csrf-token")
                if bad_origin or not csrf_ok(sess, token):
                    resp = JSONResponse({"ok": False, "code": "csrf", "message": "Güvenlik belirteci geçersiz; sayfayı yenileyin."}, status_code=403)
                    if fresh_cookie:
                        resp.set_cookie(COOKIE, fresh_cookie, httponly=True, samesite="strict", secure=cfg.secure_cookie, max_age=12 * 3600)
                    return resp
            resp = await call_next(request)
        if fresh_cookie:
            resp.set_cookie(COOKIE, fresh_cookie, httponly=True, samesite="strict", secure=cfg.secure_cookie, max_age=12 * 3600)
        return resp

    # ------------------------------------------------------------ giriş / sağlık
    @app.get("/saglik")
    def health():
        return {"ok": True}

    @app.get("/giris", response_class=HTMLResponse)
    def login_page(request: Request):
        if not cfg.password or request.state.sess["authed"]:
            return RedirectResponse("/", status_code=303)
        return render(request, "giris.html", request.state.sess)

    @app.post("/api/giris")
    async def login(request: Request):
        ip = request.client.host if request.client else "?"
        wait = sessions.throttled(ip)
        if wait:
            return json_error("hiz_siniri", f"Çok fazla deneme. {wait} sn sonra tekrar deneyin.", 429)
        body = await request.json()
        if not csrf_ok(request.state.sess, request.headers.get("x-csrf-token")):
            return json_error("csrf", "Güvenlik belirteci geçersiz; sayfayı yenileyin.", 403)
        if sessions.check_password(str(body.get("password", ""))):
            sessions.reset(ip)
            sessions.drop(request.state.sid)
            sid, _ = sessions.new(authed=True)
            resp = JSONResponse({"ok": True})
            resp.set_cookie(COOKIE, sid, httponly=True, samesite="strict", secure=cfg.secure_cookie, max_age=12 * 3600)
            return resp
        sessions.failed(ip)
        return json_error("parola", "Parola yanlış.", 401)

    @app.post("/api/cikis")
    def logout(request: Request):
        sessions.drop(request.state.sid)
        return JSONResponse({"ok": True})

    # ---------------------------------------------------------------- ana sayfa
    def recent_symbols(limit: int = 8):
        rows = db.all("SELECT ticker, market, MAX(created_at) last FROM reports WHERE hidden=0 GROUP BY ticker ORDER BY last DESC LIMIT ?", (limit,))
        out = []
        for r in rows:
            code, market = split_symbol(r["ticker"])
            s = store.get(code, market)
            out.append({"code": code, "market": market, "name": (s or {}).get("name", "")})
        return out

    def favorites():
        out = []
        for r in db.all("SELECT code, market FROM favorites ORDER BY rowid"):
            s = store.get(r["code"], r["market"])
            out.append({"code": r["code"], "market": r["market"], "name": (s or {}).get("name", "")})
        return out

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        reports_mod.scan(db, cfg.reports_dir)
        return render(request, "ana.html", request.state.sess, analysts=ANALYSTS, models=MODELS, active=jobs.active(),
                      recent=recent_symbols(), favorites=favorites(), estimate=jobs.estimate(), daily_limit=jobs.daily_limit(),
                      default_analysts=db.get_setting("default_analysts", "market,news,fundamentals").split(","),
                      default_model=db.get_setting("default_model", "standard"),
                      env_effort=cfg.env.get("TRADINGAGENTS_ANTHROPIC_EFFORT", ""), today=textutil.today_istanbul().isoformat(),
                      list_ready=sum(store.counts().values()) > 0)

    @app.get("/api/ara")
    def search(q: str = "", market: str = "all"):
        return {"results": store.search(q, market)}

    @app.get("/api/hisse/{market}/{code}")
    def stock_card(market: str, code: str):
        code = code.upper()
        if market not in ("bist", "us") or not CODE_RE.match(code):
            return json_error("gecersiz_kod", "Hisse kodu geçersiz.")
        sym = store.get(code, market)
        ticker = analysis_symbol(code, market)
        last = db.one("SELECT * FROM reports WHERE ticker=? AND hidden=0 ORDER BY created_at DESC LIMIT 1", (ticker,))
        cached = None
        if market == "bist":
            cached = any(not f.name.endswith(".fail.json") for f in cfg.cache_dir.glob(f"statements_{code}_*.json")) if cfg.cache_dir.exists() else False
        last_score = None
        if last and last["sc_total"] is not None:
            last_score = {"total": last["sc_total"], "uncertainty": last["sc_uncertainty"], "band": last["sc_band"], "confidence": last["sc_conf"],
                          "version": last["sc_version"]}
        return {"code": code, "market": market, "ticker": ticker, "name": (sym or {}).get("name"), "sector": (sym or {}).get("sector"),
                "known": bool(sym), "last": {"dir": last["dir"], "date": last["analysis_date"], "rating": last["rating"],
                                              "rating_label": RATING_TR.get((last["rating"] or "").strip().lower(), last["rating"]),
                                              "score": last_score} if last else None,
                "statements_cached": cached}

    @app.post("/api/favori")
    async def favorite(request: Request):
        b = await request.json()
        code, market = str(b.get("code", "")).upper(), b.get("market")
        if market not in ("bist", "us") or not CODE_RE.match(code):
            return json_error("gecersiz_kod", "Hisse kodu geçersiz.")
        if b.get("on", True):
            db.run("INSERT OR IGNORE INTO favorites(code, market) VALUES(?,?)", (code, market))
        else:
            db.run("DELETE FROM favorites WHERE code=? AND market=?", (code, market))
        return {"ok": True}

    def _cache_age_days(path: Path) -> int | None:
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
            fetched = datetime.fromisoformat(str(rec.get("fetched_at")))
        except (OSError, ValueError):
            return None
        return max(0, (datetime.now(timezone.utc) - fetched).days)

    def preflight_state(code: str) -> dict:
        """BIST başlatma öncesi durum: LLM yok, İş Yatırım'a gidilmez (yalnız /health, arama ve disk önbelleği)."""
        import urllib.request

        problems, health_ok, live_ok, live_secs = [], False, False, None
        if cfg.borsa_url:
            try:
                with urllib.request.urlopen(cfg.health_url, timeout=3) as r:
                    health_ok = r.status == 200
            except Exception:                           # noqa: BLE001
                health_ok = False
        if not health_ok:
            problems.append("Borsa MCP /health yanıt vermiyor")
        else:
            t0 = time.monotonic()
            try:
                probe("search_symbol", {"query": code, "market": "bist"}, 5.0)
                live_ok, live_secs = True, round(time.monotonic() - t0, 1)
            except Exception:                           # noqa: BLE001
                problems.append("hafif canlı çağrı 5 sn içinde dönmedi")
        retry_min = 0
        if cfg.cache_dir.exists():
            for f in cfg.cache_dir.glob(f"*_{code}_*.fail.json"):
                try:
                    rec = json.loads(f.read_text(encoding="utf-8"))
                    left = 30 * 60 - (datetime.now(timezone.utc) - datetime.fromisoformat(rec["fetched_at"])).total_seconds()
                except (OSError, ValueError, KeyError):
                    continue
                if left > 0:
                    retry_min = max(retry_min, int(left // 60) + 1)
        if retry_min:
            problems.append(f"bu hisse için son çekim başarısız ({retry_min} dk sonra yeniden denenecek)")
        age = _cache_age_days(cfg.cache_dir / f"statements_{code}_q.json") if cfg.cache_dir.exists() else None
        base = {"health": health_ok, "live": live_ok, "live_seconds": live_secs, "statements_age_days": age, "retry_minutes": retry_min}
        if problems:
            if not health_ok or not live_ok:
                msg = "Borsa MCP şu an yanıt vermiyor"
                if retry_min:
                    msg += f"; ayrıca bu hisse için son çekim başarısız ({retry_min} dk sonra yeniden denenecek)"
                msg += "."
            else:
                msg = f"Bu hisse için son çekim başarısız ({retry_min} dk sonra yeniden denenecek)."
            return {**base, "state": "sorunlu", "message": msg + " Rapor büyük olasılıkla Yahoo verisiyle çıkar.", "problems": problems}
        if age is not None:
            when = "bugün" if age == 0 else f"{age} gün önce"
            return {**base, "state": "hazir", "message": f"Mali tablo önbellekte ({when})."}
        return {**base, "state": "ilk", "message": "Mali tablo ilk kez çekilecek; 1-2 dk sürebilir."}

    @app.get("/api/onkontrol/{market}/{code}")
    def preflight(market: str, code: str):
        code = code.upper()
        if market not in ("bist", "us") or not CODE_RE.match(code):
            return json_error("gecersiz_kod", "Hisse kodu geçersiz.")
        if market != "bist":
            return {"applicable": False}
        return {"applicable": True, **preflight_state(code)}

    @app.post("/api/rapor/{dirname}/takip")
    async def track_mode(dirname: str, request: Request):
        b = await request.json()
        if not reports_mod.get_report(db, dirname):
            return json_error("yok", "Rapor bulunamadı.", 404)
        mode = b.get("mode")
        if mode not in ("exclude", "include", "auto"):
            return json_error("gecersiz", "mode exclude, include ya da auto olmalı.")
        reports_mod.set_track_mode(db, dirname, None if mode == "auto" else mode)
        return {"ok": True}

    # --------------------------------------------------------------- analiz / iş
    @app.post("/api/analiz")
    async def start_analysis(request: Request):
        b = await request.json()
        market = b.get("market")
        code = str(b.get("code", "")).strip().upper()
        try:
            validate_ticker(code)
            symbol = analysis_symbol(code, market) if market in ("bist", "us") else None
            if symbol is None:
                raise JobError("gecersiz_piyasa", "Piyasa bist ya da us olmalı.")
            job = jobs.enqueue(symbol, market, b.get("date"), b.get("options"), force=bool(b.get("force")))
        except JobError as e:
            extra = {}
            if e.code == "bugun_var":
                last = db.one("SELECT dir FROM reports WHERE ticker=? ORDER BY created_at DESC LIMIT 1", (analysis_symbol(code, market),))
                extra["report"] = last["dir"] if last else None
            return JSONResponse({"ok": False, "code": e.code, "message": e.message, **extra}, status_code=e.status)
        return {"ok": True, "job": job["id"]}

    @app.get("/api/isler/{job_id}")
    def job_state(job_id: int):
        v = jobs.view(job_id)
        if not v:
            return json_error("yok", "Koşu bulunamadı.", 404)
        v["coverage"] = jobs.live_coverage(job_id)
        v["core_warning"] = [c["item"] for c in v["coverage"] if c["item"] in CORE_WATCH and ("yedek" in c["status"] or c["status"].startswith(("yok", "ulaşılamadı")))]
        return v

    @app.post("/api/isler/{job_id}/durdur")
    def job_stop(job_id: int):
        try:
            return {"ok": True, "job": jobs.stop(job_id)}
        except JobError as e:
            return json_error(e.code, e.message, e.status)

    @app.get("/calisma/{job_id}", response_class=HTMLResponse)
    def job_page(request: Request, job_id: int):
        v = jobs.view(job_id)
        if not v:
            return render(request, "yok.html", request.state.sess, status=404, what="Koşu")
        return render(request, "calisma.html", request.state.sess, job=v, stages=STAGES, status_tr=STATUS_TR)

    # -------------------------------------------------------------------- rapor
    def report_ctx(r: dict) -> dict:
        r = dict(r)
        r["market_label"] = "BIST" if r["market"] == "bist" else "ABD"
        return r

    def bar_pct(score) -> int:
        return abs(int(score or 0)) * 25            # −2…+2 → ortadan en çok %50

    @app.get("/rapor/{dirname}", response_class=HTMLResponse)
    def report_page(request: Request, dirname: str):
        reports_mod.scan(db, cfg.reports_dir)
        r = reports_mod.get_report(db, dirname)
        if not r:
            return render(request, "yok.html", request.state.sess, status=404, what="Rapor")
        prev = db.one("SELECT dir FROM reports WHERE ticker=? AND created_at<? AND hidden=0 ORDER BY created_at DESC LIMIT 1", (r["ticker"], r["created_at"]))
        verdict = tracking.classify(reports_mod.list_reports(db, ticker=r["ticker"])).get(r["dir"]) or {"state": "disarida", "reason": "", "auto": True, "can_include": False}
        return render(request, "rapor.html", request.state.sess, r=report_ctx(r), prev=prev["dir"] if prev else None,
                      sc=r.get("scorecard"), verdict=verdict, bar=bar_pct)

    @app.get("/rapor/{dirname}/govde")
    def report_body(dirname: str):
        p = reports_mod.safe_path(cfg.reports_dir, dirname, "complete_report.html")
        if not p:
            return Response("Rapor bulunamadı.", status_code=404, media_type="text/plain; charset=utf-8")
        resp = FileResponse(p, media_type="text/html; charset=utf-8")
        resp.headers["Content-Security-Policy"] = REPORT_CSP     # içeriği model üretti: betik yok, kısıtlı bağlam
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    @app.get("/rapor/{dirname}/md")
    def report_md(dirname: str):
        p = reports_mod.safe_path(cfg.reports_dir, dirname, "complete_report.md")
        if not p:
            return Response("Rapor bulunamadı.", status_code=404, media_type="text/plain; charset=utf-8")
        resp = FileResponse(p, media_type="text/plain; charset=utf-8")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    @app.post("/api/rapor/{dirname}/gizle")
    async def hide(dirname: str, request: Request):
        b = await request.json()
        if not reports_mod.get_report(db, dirname):
            return json_error("yok", "Rapor bulunamadı.", 404)
        reports_mod.set_hidden(db, dirname, bool(b.get("hidden", True)))
        return {"ok": True}

    @app.get("/karsilastir", response_class=HTMLResponse)
    def compare(request: Request, a: str = "", b: str = ""):
        ra, rb = reports_mod.get_report(db, a), reports_mod.get_report(db, b)
        if not ra or not rb:
            return render(request, "yok.html", request.state.sess, status=404, what="Karşılaştırılacak rapor")
        ds = dbindex.dim_scores(db, [a, b])
        keys: dict = {}
        for d in (ds[a], ds[b]):
            for k, v in d.items():
                keys.setdefault(k, v["title"] or k)
        dim_rows = []
        for k, title in keys.items():
            x, y = ds[a].get(k), ds[b].get(k)
            sa = x["score"] if x and x["assessable"] else None
            sb = y["score"] if y and y["assessable"] else None
            ca = x["contribution"] if x and x["assessable"] else None
            cb = y["contribution"] if y and y["assessable"] else None
            dim_rows.append({"key": k, "title": title, "sa": sa, "sb": sb, "ca": ca, "cb": cb,
                             "ds": (sb - sa) if sa is not None and sb is not None else None,
                             "dc": (cb - ca) if ca is not None and cb is not None else None})
        ma, mb = dbindex.metrics_of(db, a), dbindex.metrics_of(db, b)
        met_rows = [{"key": k, "va": ma[k]["value"], "vb": mb[k]["value"], "ra": ma[k]["raw"], "rb": mb[k]["raw"],
                     "diff": mb[k]["value"] - ma[k]["value"]}
                    for k in ma if k in mb and not k.startswith(("kosu:", "kapsam:"))]
        sa_, sb_ = dbindex.sections_of(db, a), dbindex.sections_of(db, b)
        sec_rows = [{"section": k, "title": (sa_.get(k) or sb_.get(k))["title"], "a": sa_.get(k), "b": sb_.get(k)}
                    for k in sorted(set(sa_) | set(sb_))]
        va, vb = ra.get("sc_version"), rb.get("sc_version")
        warn = None
        if (va is None) != (vb is None) or (va is not None and va != vb):
            warn = "Bu iki rapor farklı skor kartı sürümlerinde (ya da biri skor kartsız); puan farkları doğrudan karşılaştırılamayabilir."
        return render(request, "karsilastir.html", request.state.sess, a=report_ctx(ra), b=report_ctx(rb), dim_rows=dim_rows,
                      met_rows=met_rows, sec_rows=sec_rows, version_warn=warn)

    # ------------------------------------------------------------------- arşiv
    @app.get("/arsiv", response_class=HTMLResponse)
    def archive(request: Request, ticker: str = "", market: str = "", karar: str = "", bas: str = "", bit: str = "",
                sirala: str = "created_at", yon: str = "azalan", gizli: str = "", bant: str = "", guven: str = "", ara: str = ""):
        reports_mod.scan(db, cfg.reports_dir)
        rows = reports_mod.list_reports(db, ticker=ticker.strip().upper() or None, market=market or None, group=karar or None,
                                        start=bas or None, end=bit or None, include_hidden=bool(gizli), sort=sirala, desc=yon != "artan",
                                        band=bant or None, conf=guven or None)
        verdicts = tracking.classify(reports_mod.list_reports(db, include_hidden=True))
        for r in rows:
            r["verdict"] = verdicts.get(r["dir"])
        return render(request, "arsiv.html", request.state.sess, rows=rows, f={"ticker": ticker, "market": market, "karar": karar, "bas": bas,
                      "bit": bit, "sirala": sirala, "yon": yon, "gizli": gizli, "bant": bant, "guven": guven, "ara": ara},
                      hits=dbindex.search(db, ara) if ara.strip() else None,
                      single=ticker.strip().upper() or None, bands=reports_mod.BAND_ORDER, confs=("Yüksek", "Orta", "Düşük"))

    # --------------------------------------------------- hisseler arası tablo + CSV
    def table_ctx(market: str, sirala: str, yon: str):
        market = market if market in ("bist", "us") else ""
        cols, rows = dbindex.build_table(db, market or None, sirala, yon == "azalan")
        return market, cols, rows

    def csv_response(name: str, header: list, rows: list) -> Response:
        buf = io.StringIO()
        buf.write("﻿")
        w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
        w.writerow(header)
        for r in rows:
            w.writerow(["" if v is None else (str(v).replace(".", ",") if isinstance(v, float) else ("'" + v) if isinstance(v, str) and v and v[0] in "=+-@" and not v[1:2].isdigit() else v) for v in r])
        resp = Response(buf.getvalue().encode("utf-8"), media_type="text/csv; charset=utf-8")
        resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/tablo", response_class=HTMLResponse)
    def table_page(request: Request, piyasa: str = "", sirala: str = "ticker", yon: str = "artan"):
        reports_mod.scan(db, cfg.reports_dir)
        market, cols, rows = table_ctx(piyasa, sirala, yon)
        return render(request, "tablo.html", request.state.sess, cols=cols, rows=rows,
                      f={"piyasa": market, "sirala": sirala, "yon": yon})

    @app.get("/api/tablo.csv")
    def table_csv(piyasa: str = "", sirala: str = "ticker", yon: str = "artan"):
        reports_mod.scan(db, cfg.reports_dir)
        market, cols, rows = table_ctx(piyasa, sirala, yon)
        header = ["Hisse", "Piyasa", "Analiz tarihi", "Karar", "Toplam puan", "Bant", "Güven", "Belirsizlik", "Mali tablo yaşı (gün)"] + \
                 [c["title"] for c in cols]
        out = [[r["ticker"], "BIST" if r["market"] == "bist" else "ABD", r["analysis_date"],
                RATING_TR.get((r["rating"] or "").strip().lower(), r["rating"]), r["sc_total"], r["sc_band"], r["sc_conf"],
                r["sc_uncertainty"], r["age"]] + [r["dims"].get(c["key"]) for c in cols] for r in rows]
        return csv_response("hisseler.csv", header, out)

    @app.get("/api/rapor-verisi.csv")
    def report_data_csv():
        reports_mod.scan(db, cfg.reports_dir)
        rows = db.all("SELECT r.dir, r.ticker, r.analysis_date, r.rating, r.sc_total, d.key, d.title, d.weight, d.effective_weight, "
                      "d.score, d.assessable, d.contribution FROM score_dimensions d JOIN reports r ON r.dir=d.dir "
                      "WHERE r.hidden=0 ORDER BY r.created_at, r.dir, d.rowid")
        header = ["Rapor", "Hisse", "Analiz tarihi", "Karar", "Toplam puan", "Boyut anahtarı", "Boyut", "Ağırlık", "Etkin ağırlık",
                  "Puan", "Değerlendirilebilir", "Katkı"]
        out = [[r["dir"], r["ticker"], r["analysis_date"], RATING_TR.get((r["rating"] or "").strip().lower(), r["rating"]),
                r["sc_total"], r["key"], r["title"], r["weight"], r["effective_weight"], r["score"],
                "evet" if r["assessable"] else "hayır", r["contribution"]] for r in rows]
        return csv_response("rapor-verisi.csv", header, out)

    # -------------------------------------------------------------------- takip
    @app.get("/takip", response_class=HTMLResponse)
    def track(request: Request, hepsi: str = ""):
        show_excluded = hepsi
        reports_mod.scan(db, cfg.reports_dir)
        reps = [r for r in reports_mod.list_reports(db) if r.get("analysis_date") and r.get("quick_model") != "sahte"]
        verdicts = tracking.classify(reps)
        include_all = bool(show_excluded)
        rows = tracking.build(reps, price_provider)
        for row in rows:
            v = verdicts.get(row["dir"]) or {"state": "disarida", "reason": "", "auto": True, "can_include": False}
            row["track_state"], row["track_reason"], row["track_auto"], row["can_include"] = v["state"], v["reason"], v["auto"], v["can_include"]
            row["track_manual"] = bool(v.get("manual"))
        counted = sum(1 for r in rows if r["track_state"] == "sayilir")
        excluded = [r for r in rows if r["track_state"] == "disarida"]
        superseded = sum(1 for r in rows if r["track_state"] == "yerine")
        shown = rows if include_all else [r for r in rows if r["track_state"] == "sayilir"]
        return render(request, "takip.html", request.state.sess, rows=shown, summary=tracking.group_summary(rows),
                      bands=tracking.band_summary(rows), horizons=tracking.HORIZONS, min_sample=tracking.MIN_SAMPLE,
                      track_counts={"counted": counted, "excluded": len(excluded), "superseded": superseded, "total": len(rows)},
                      show_excluded=include_all)

    @app.get("/hisse/{ticker}", response_class=HTMLResponse)
    def stock_page(request: Request, ticker: str):
        reports_mod.scan(db, cfg.reports_dir)
        t = ticker.upper()
        if not CODE_RE.match(t):
            return render(request, "yok.html", request.state.sess, status=404, what="Hisse")
        runs = sorted(reports_mod.list_reports(db, ticker=t), key=lambda r: (r["created_at"], r["dir"]))
        if not runs:
            return render(request, "yok.html", request.state.sess, status=404, what="Bu hissenin koşusu")
        verdicts = tracking.classify(runs)
        last_by_ver: dict = {}
        for r in runs:
            r["verdict"] = verdicts.get(r["dir"])
            v = r.get("sc_version")
            prev = last_by_ver.get(v) if v is not None else None
            r["delta"] = (r["sc_total"] - prev["sc_total"]) if prev else None
            if v is not None:
                last_by_ver[v] = r
        code, market = split_symbol(t)
        sym = store.get(code, market)
        versions = sorted({r["sc_version"] for r in runs if r.get("sc_version") is not None})
        ds = dbindex.dim_scores(db, [r["dir"] for r in runs])
        dim_cols: dict = {}
        for r in runs:
            r["dims"] = {k: d["score"] for k, d in ds[r["dir"]].items() if d["assessable"]}
            for k, d in ds[r["dir"]].items():
                dim_cols.setdefault(k, d["title"] or k)
        return render(request, "hisse.html", request.state.sess, ticker=t, stock_name=(sym or {}).get("name", ""), runs=runs, versions=versions, dim_cols=dim_cols,
                      same_day={d for d in {r["analysis_date"] for r in runs} if sum(1 for r in runs if r["analysis_date"] == d) > 1})

    # ------------------------------------------------------------ sistem / ayar
    def system_state():
        import urllib.request

        health = {"ok": False, "detail": "BORSA_MCP_URL tanımlı değil"}
        if cfg.borsa_url:
            try:
                with urllib.request.urlopen(cfg.health_url, timeout=3) as r:
                    health = {"ok": r.status == 200, "detail": f"HTTP {r.status}"}
            except Exception as exc:                    # noqa: BLE001
                health = {"ok": False, "detail": type(exc).__name__}
        size = 0
        if cfg.cache_dir.exists():
            size = sum(p.stat().st_size for p in cfg.cache_dir.glob("*") if p.is_file())
        return health, size

    def versions_info() -> dict:
        try:
            from tradingagents import scorecard as _sc
            card_version = _sc.SCORECARD_VERSION
        except Exception:                               # noqa: BLE001
            card_version = None
        return {"scorecard": card_version, "borsa_patch": cfg.env.get("BORSA_MCP_YAMA", "bilinmiyor"),
                "borsa_commit": cfg.env.get("BORSA_MCP_COMMIT", "bilinmiyor")}

    @app.get("/sistem", response_class=HTMLResponse)
    def system(request: Request):
        health, size = system_state()
        ok, wait = store.manual_allowed()
        return render(request, "sistem.html", request.state.sess, health=health, cache_size=size, keys=keys_present(cfg),
                      versions=versions_info(),
                      updates=store.last_updates(), manual_ok=ok, manual_wait=wait, daily_limit=jobs.daily_limit(),
                      default_analysts=db.get_setting("default_analysts", "market,news,fundamentals").split(","),
                      default_model=db.get_setting("default_model", "standard"), analysts=ANALYSTS, models=MODELS,
                      fake=cfg.fake_runner)

    @app.post("/api/ayarlar")
    async def settings(request: Request):
        b = await request.json()
        try:
            limit = int(b.get("daily_limit", jobs.daily_limit()))
        except (TypeError, ValueError):
            return json_error("gecersiz", "Günlük sınır sayı olmalı.")
        if not 1 <= limit <= 200:
            return json_error("gecersiz", "Günlük sınır 1 ile 200 arasında olmalı.")
        analysts = b.get("default_analysts") or ["market", "news", "fundamentals"]
        model = b.get("default_model") or "standard"
        if not isinstance(analysts, list) or any(a not in ANALYSTS for a in analysts) or not analysts or model not in MODELS:
            return json_error("gecersiz", "Varsayılan analist ya da model geçersiz.")
        db.set_setting("daily_limit", str(limit))
        db.set_setting("default_analysts", ",".join(analysts))
        db.set_setting("default_model", model)
        return {"ok": True}

    @app.post("/api/liste/guncelle")
    def update_now():
        ok, wait = store.manual_allowed()
        if not ok:
            return json_error("bekle", f"Elle güncelleme saatte en çok 1 kez; {wait // 60 + 1} dk sonra tekrar deneyin.", 429)
        store.mark_manual()
        threading.Thread(target=update_lists, name="symbols-manual", daemon=True).start()
        return {"ok": True, "message": "Güncelleme arka planda başladı."}

    @app.post("/api/onbellek/temizle")
    async def clear_cache(request: Request):
        b = await request.json()
        code = str(b.get("code", "")).strip().upper()
        if not CODE_RE.match(code):
            return json_error("gecersiz_kod", "Hisse kodu geçersiz.")
        code = code[:-3] if code.endswith(".IS") else code
        n = 0
        if cfg.cache_dir.exists():
            pat = re.compile(rf"(^|_){re.escape(code)}(_|\.)")
            for p in cfg.cache_dir.glob("*.json"):
                if pat.search(p.name):
                    p.unlink()
                    n += 1
        return {"ok": True, "deleted": n}

    return app


def main() -> None:                                    # python -m app.server
    import uvicorn

    cfg = from_env()
    check_bind(cfg)
    uvicorn.run(create_app(cfg), host="0.0.0.0", port=8080, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
