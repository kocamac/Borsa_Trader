"""İş kuyruğu: tek seferde tek koşu, en fazla 5 sıra, günlük sınır, durdurma, aşama izleme.

Analiz alt süreç olarak çalışır (shell yok, argüman listesi); Docker soketi kullanılmaz.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import reports as reports_mod
from .config import Config
from .db import Database
from .symbols import CODE_RE
from .textutil import ISTANBUL, today_istanbul, utcnow_iso

ANALYSTS = {"market": "Teknik", "news": "Haber", "fundamentals": "Temel", "social": "Duyarlılık"}
MODELS = {"standard": "Standart", "economy": "Ekonomik"}
EFFORTS = ("", "low", "medium", "high")
ECONOMY_MODEL = "claude-haiku-4-5"
STAGES = ["Analistler", "Araştırma", "Trader", "Risk", "Portföy"]
ANALYST_FILE = {"market": "market_report.md", "social": "sentiment_report.md", "news": "news_report.md",
                "fundamentals": "fundamentals_report.md"}
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_BOX = set("╭╮╰╯│─├┤┌┐└┘┬┴┼═║")
ACTIVE = ("sirada", "calisiyor")


class JobError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def validate_ticker(symbol: str) -> str:
    s = (symbol or "").strip().upper()
    if not CODE_RE.fullmatch(s):
        raise JobError("gecersiz_kod", "Hisse kodu geçersiz (harf, rakam ve . ^ = - karakterleri, en çok 15).")
    return s


def validate_date(value: str | None) -> str:
    if not value:
        return today_istanbul().isoformat()
    try:
        d = date.fromisoformat(value)
    except ValueError:
        raise JobError("gecersiz_tarih", "Tarih YYYY-AA-GG biçiminde olmalı.") from None
    if d > today_istanbul():
        raise JobError("gecersiz_tarih", "Gelecek tarihli analiz başlatılamaz.")
    return d.isoformat()


def validate_options(raw: dict | None) -> dict:
    raw = raw or {}
    analysts = raw.get("analysts") or ["market", "news", "fundamentals"]
    if not isinstance(analysts, list) or not analysts or any(a not in ANALYSTS for a in analysts):
        raise JobError("gecersiz_analist", "Analist seçimi geçersiz.")
    ordered = [a for a in ANALYSTS if a in analysts]
    model = raw.get("model") or "standard"
    if model not in MODELS:
        raise JobError("gecersiz_model", "Model seçimi geçersiz.")
    effort = raw.get("effort") or ""
    if effort not in EFFORTS:
        raise JobError("gecersiz_duzey", "Düşünme düzeyi geçersiz.")
    return {"analysts": ordered, "model": model, "effort": effort,
            "refresh": bool(raw.get("refresh")), "no_borsa": bool(raw.get("no_borsa"))}


def clean_log_line(line: str) -> str | None:
    line = _ANSI.sub("", line).rstrip()
    stripped = line.strip()
    if not stripped:
        return None
    if stripped[0] in _BOX or all(ch in _BOX or ch == " " for ch in stripped):
        return None
    return line[:400]


def _row(r) -> dict:
    d = dict(r)
    d["options"] = json.loads(d.get("options") or "{}")
    return d


class JobManager:
    def __init__(self, cfg: Config, db: Database, on_finish=None):
        self.cfg, self.db = cfg, db
        self.on_finish = on_finish or (lambda job: None)
        self._procs: dict[int, subprocess.Popen] = {}
        self._stop_flags: set[int] = set()
        self._thread: threading.Thread | None = None
        self._halt = threading.Event()
        cfg.jobs_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------- ayarlar
    def daily_limit(self) -> int:
        try:
            return max(1, int(self.db.get_setting("daily_limit", str(self.cfg.daily_limit_default))))
        except ValueError:
            return self.cfg.daily_limit_default

    def _today_count(self) -> int:
        n = 0
        today = today_istanbul()
        for r in self.db.all("SELECT created_at, status, started_at FROM jobs"):
            if r["status"] == "hata" and not r["started_at"]:
                continue
            if datetime.fromisoformat(r["created_at"]).astimezone(ISTANBUL).date() == today:
                n += 1
        return n

    # --------------------------------------------------------- kuyruk girişi
    def enqueue(self, symbol: str, market: str, analysis_date: str | None, options: dict | None, force: bool = False) -> dict:
        symbol = validate_ticker(symbol)
        if market not in ("bist", "us"):
            raise JobError("gecersiz_piyasa", "Piyasa bist ya da us olmalı.")
        analysis_date = validate_date(analysis_date)
        opts = validate_options(options)
        if self._today_count() >= self.daily_limit():
            raise JobError("gunluk_sinir", f"Günlük koşu sınırına ({self.daily_limit()}) ulaşıldı. Ayarlardan değiştirilebilir.", 429)
        queued = self.db.one("SELECT COUNT(*) n FROM jobs WHERE status='sirada'")["n"]
        if queued >= self.cfg.queue_max:
            raise JobError("sira_dolu", f"Sıra dolu (en fazla {self.cfg.queue_max} bekleyen koşu).", 429)
        if not force:
            dup = self._same_day(symbol, analysis_date)
            if dup:
                raise JobError("bugun_var", dup, 409)
        job_id = self.db.run(
            "INSERT INTO jobs(ticker, market, analysis_date, options, status, created_at) VALUES(?,?,?,?,?,?)",
            (symbol, market, analysis_date, json.dumps(opts), "sirada", utcnow_iso()))
        return self.get(job_id)

    def _same_day(self, symbol: str, analysis_date: str) -> str | None:
        today = today_istanbul()
        for r in self.db.all("SELECT status, created_at FROM jobs WHERE ticker=? AND analysis_date=? AND status IN ('sirada','calisiyor','bitti')",
                             (symbol, analysis_date)):
            if datetime.fromisoformat(r["created_at"]).astimezone(ISTANBUL).date() == today:
                return "Bu hisse bugün zaten analiz edildi (ya da sırada). Raporu açabilir ya da yine de çalıştırabilirsiniz."
        for r in self.db.all("SELECT created_at FROM reports WHERE ticker=? AND analysis_date=?", (symbol, analysis_date)):
            if datetime.fromisoformat(r["created_at"]).astimezone(ISTANBUL).date() == today:
                return "Bu hisse bugün zaten analiz edildi. Raporu açabilir ya da yine de çalıştırabilirsiniz."
        return None

    # --------------------------------------------------------------- okuma
    def get(self, job_id: int) -> dict | None:
        r = self.db.one("SELECT * FROM jobs WHERE id=?", (job_id,))
        return _row(r) if r else None

    def recent(self, limit: int = 20) -> list[dict]:
        return [_row(r) for r in self.db.all("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))]

    def active(self) -> list[dict]:
        return [_row(r) for r in self.db.all("SELECT * FROM jobs WHERE status IN ('sirada','calisiyor') ORDER BY id")]

    def queue_position(self, job: dict) -> int:
        if job["status"] != "sirada":
            return 0
        return self.db.one("SELECT COUNT(*) n FROM jobs WHERE status IN ('sirada','calisiyor') AND id<=?", (job["id"],))["n"]

    def estimate(self) -> dict | None:
        rows = self.db.all("SELECT tokens_in, tokens_out, seconds FROM reports WHERE tokens_in IS NOT NULL AND quick_model<>'sahte' "
                           "ORDER BY created_at DESC LIMIT 10")
        if not rows:
            return None
        n = len(rows)
        return {"runs": n, "tokens_in": int(sum(r["tokens_in"] or 0 for r in rows) / n),
                "tokens_out": int(sum(r["tokens_out"] or 0 for r in rows) / n),
                "seconds": int(sum(r["seconds"] or 0 for r in rows) / n)}

    # ------------------------------------------------------------- aşamalar
    def stages(self, job: dict) -> list[dict]:
        run_dir = self.cfg.run_logs_dir / job["ticker"] / job["analysis_date"] / "reports"
        started = job.get("started_at")
        since = datetime.fromisoformat(started).timestamp() - 2 if started else None

        def fresh(name: str) -> bool:
            p = run_dir / name
            return since is not None and p.exists() and p.stat().st_mtime >= since

        if job["status"] == "bitti":
            return [{"name": n, "state": "bitti"} for n in STAGES]
        analysts = job["options"].get("analysts") or []
        done = [
            bool(analysts) and all(fresh(ANALYST_FILE[a]) for a in analysts if a in ANALYST_FILE),
            fresh("investment_plan.md"), fresh("trader_investment_plan.md"), fresh("final_trade_decision.md"), False,
        ]
        out, current_set = [], False
        for name, d in zip(STAGES, done):
            if d:
                out.append({"name": name, "state": "bitti"})
            elif not current_set and job["status"] == "calisiyor":
                out.append({"name": name, "state": "suruyor"})
                current_set = True
            else:
                out.append({"name": name, "state": "bekliyor"})
        return out

    def live_coverage(self, job_id: int) -> list[dict]:
        """Çalışan koşunun o ana kadarki veri kapsamı (çekirdek `TRADINGAGENTS_COVERAGE_FILE` ile yazar); yoksa boş."""
        try:
            rows = json.loads((self.cfg.jobs_dir / f"{job_id}.coverage.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [r for r in rows if isinstance(r, dict) and {"item", "source", "status"} <= set(r)] if isinstance(rows, list) else []

    def log_tail(self, job_id: int, limit: int = 120) -> list[str]:
        path = self.cfg.jobs_dir / f"{job_id}.log"
        try:
            raw = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        lines = [c for c in (clean_log_line(x) for x in raw[-1500:]) if c]
        return lines[-limit:]

    def activity(self, job: dict, limit: int = 40) -> list[str]:
        path = self.cfg.run_logs_dir / job["ticker"] / job["analysis_date"] / "message_tool.log"
        started = job.get("started_at")
        try:
            if not started or path.stat().st_mtime < datetime.fromisoformat(started).timestamp() - 2:
                return []
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        return [l[:240] for l in lines if "[Tool Call]" in l][-limit:]

    def view(self, job_id: int) -> dict | None:
        job = self.get(job_id)
        if not job:
            return None
        end = datetime.fromisoformat(job["finished_at"]) if job["finished_at"] else datetime.now(timezone.utc)
        elapsed = (end - datetime.fromisoformat(job["started_at"])).total_seconds() if job["started_at"] else 0
        return {**job, "elapsed": int(elapsed), "stages": self.stages(job), "log": self.log_tail(job_id),
                "activity": self.activity(job), "position": self.queue_position(job), "estimate": self.estimate()}

    # ------------------------------------------------------------ çalıştırma
    def command(self, job: dict) -> tuple[list[str], dict]:
        o = job["options"]
        args = ["--ticker", job["ticker"], "--date", job["analysis_date"], "--analysts", ",".join(o["analysts"]), "--save", "--no-show"]
        env = dict(os.environ)
        env["WEB_DATA_DIR"] = str(self.cfg.data_dir)
        env["TRADINGAGENTS_COVERAGE_FILE"] = str(self.cfg.jobs_dir / f"{job['id']}.coverage.json")
        if o.get("model") == "economy":
            env["TRADINGAGENTS_QUICK_THINK_LLM"] = ECONOMY_MODEL
        if o.get("effort"):
            env["TRADINGAGENTS_ANTHROPIC_EFFORT"] = o["effort"]
        if o.get("no_borsa"):
            env["BORSA_MCP_DISABLED"] = "1"
        elif o.get("refresh"):
            env["BORSA_MCP_REFRESH"] = "1"
        if self.cfg.fake_runner:
            env["WEB_FAKE_DELAY"] = str(self.cfg.fake_delay)
            if self.cfg.fake_source:
                env["WEB_FAKE_SOURCE"] = str(self.cfg.fake_source)
            return [sys.executable, "-m", "app.fake_runner", *args], env
        return [*self.cfg.cli, *args], env

    def start(self) -> None:
        self.recover()
        self._thread = threading.Thread(target=self._loop, name="job-worker", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._halt.set()
        for jid, proc in list(self._procs.items()):
            self._kill(proc)

    def recover(self) -> None:
        """Servis yeniden başladıysa yarıda kalan koşuları 'hata' yapar (alt süreçler zaten ölmüştür)."""
        for r in self.db.all("SELECT id, pid FROM jobs WHERE status='calisiyor'"):
            if r["pid"]:
                try:
                    os.killpg(r["pid"], signal.SIGKILL)
                except (ProcessLookupError, PermissionError, OSError):
                    pass
            self.db.run("UPDATE jobs SET status='hata', finished_at=?, error=? WHERE id=?",
                        (utcnow_iso(), "Servis yeniden başladığı için koşu yarıda kaldı.", r["id"]))

    def _loop(self) -> None:
        while not self._halt.is_set():
            try:
                self.tick()
            except Exception:                      # noqa: BLE001  (işçi hiçbir hatada ölmemeli)
                pass
            self._halt.wait(0.5)

    def tick(self) -> None:
        """Bir adım: çalışan koşuyu izle ya da sıradakini başlat (testler doğrudan çağırabilir)."""
        running = [jid for jid, p in self._procs.items()]
        for jid in running:
            proc = self._procs[jid]
            if proc.poll() is not None:
                self._finish(jid, proc)
        if self._procs:
            return
        nxt = self.db.one("SELECT * FROM jobs WHERE status='sirada' ORDER BY id LIMIT 1")
        if nxt:
            self._spawn(_row(nxt))

    def _spawn(self, job: dict) -> None:
        cmd, env = self.command(job)
        log = open(self.cfg.jobs_dir / f"{job['id']}.log", "wb")
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env,
                                    cwd=str(Path(__file__).resolve().parent.parent), shell=False, start_new_session=True)
        except OSError as exc:
            log.close()
            self.db.run("UPDATE jobs SET status='hata', started_at=?, finished_at=?, error=? WHERE id=?",
                        (utcnow_iso(), utcnow_iso(), f"Başlatılamadı: {exc}", job["id"]))
            return
        log.close()
        self._procs[job["id"]] = proc
        self.db.run("UPDATE jobs SET status='calisiyor', started_at=?, pid=? WHERE id=?", (utcnow_iso(), proc.pid, job["id"]))

    def _kill(self, proc: subprocess.Popen) -> None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            return
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass

    def stop(self, job_id: int) -> dict:
        job = self.get(job_id)
        if not job:
            raise JobError("yok", "Koşu bulunamadı.", 404)
        if job["status"] == "sirada":
            self.db.run("UPDATE jobs SET status='durduruldu', finished_at=?, error=? WHERE id=?",
                        (utcnow_iso(), "Sıradayken iptal edildi.", job_id))
        elif job["status"] == "calisiyor":
            self._stop_flags.add(job_id)
            proc = self._procs.get(job_id)
            if proc:
                self._kill(proc)
            else:
                self.recover()
            self.tick()
        else:
            raise JobError("bitmis", "Bu koşu zaten bitmiş.", 409)
        return self.get(job_id)

    def _finish(self, jid: int, proc: subprocess.Popen) -> None:
        self._procs.pop(jid, None)
        code = proc.returncode
        stopped = jid in self._stop_flags
        self._stop_flags.discard(jid)
        job = self.get(jid)
        report_dir = self._find_report(job) if code == 0 else None
        if stopped:
            status, error = "durduruldu", "Kullanıcı durdurdu; yarım kalan çıktı rapor sayılmaz."
        elif code == 0 and report_dir:
            status, error = "bitti", None
        else:
            tail = [l for l in self.log_tail(jid, 6) if l.strip()]
            status, error = "hata", (f"Çıkış kodu {code}. " + " | ".join(tail[-3:]))[:600] if code != 0 else "Rapor klasörü bulunamadı."
        self.db.run("UPDATE jobs SET status=?, finished_at=?, exit_code=?, report_dir=?, error=? WHERE id=?",
                    (status, utcnow_iso(), code, report_dir, error, jid))
        try:
            self.on_finish(self.get(jid))
        except Exception:                          # noqa: BLE001
            pass

    def _find_report(self, job: dict) -> str | None:
        log = (self.cfg.jobs_dir / f"{job['id']}.log").read_text(encoding="utf-8", errors="replace") if (self.cfg.jobs_dir / f"{job['id']}.log").exists() else ""
        m = re.search(r"Report saved to:\s*\n?\s*(\S+)", log)
        if m:
            name = Path(m.group(1)).name
            if reports_mod.DIR_RE.match(name) and (self.cfg.reports_dir / name).is_dir():
                return name
        started = datetime.fromisoformat(job["started_at"]).timestamp() - 2 if job.get("started_at") else 0
        cands = [p for p in self.cfg.reports_dir.glob(f"{job['ticker']}_*") if p.is_dir() and p.stat().st_mtime >= started]
        return max(cands, key=lambda p: p.stat().st_mtime).name if cands else None
