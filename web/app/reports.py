"""Rapor arşivi: data/logs/reports klasörünü tarar, özeti SQLite'a işler, dosyaları güvenle sunar."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from . import dbindex
from .db import Database

DIR_RE = re.compile(r"^(?P<ticker>[A-Z0-9.^=\-]{1,15})_(?P<day>\d{8})_(?P<hour>\d{6})$")
RATING_GROUPS = {
    "buy": "Al", "overweight": "Al", "hold": "Tut", "neutral": "Tut", "underweight": "Sat", "sell": "Sat",
}
GROUP_ORDER = ("Al", "Tut", "Sat")
# Ekranda yazan karar etiketleri: arayüz "al/sat" demez, derece adını yön olarak yazar (iç anahtarlar değişmez).
GROUP_LABEL = {"Al": "Artır", "Tut": "Tut", "Sat": "Azalt"}
PARSE_VER = 3
BAND_ORDER = ("Belirgin olumlu", "Olumlu", "Nötr", "Olumsuz", "Belirgin olumsuz", "Veri yetersiz")
CORE_STATEMENTS = ("Fiyat verisi (OHLCV)", "Bilanço", "Gelir tablosu")


def market_of(ticker: str) -> str:
    return "bist" if ticker.upper().endswith(".IS") else "us"


def rating_group(rating: str | None) -> str | None:
    return RATING_GROUPS.get((rating or "").strip().lower())


def _num(text: str | None) -> float | None:
    """İlk sayıyı okur ("195", "195.5 TL", "₺1.234,5"); sayı yoksa ("not provided") None."""
    if text is None:
        return None
    m = re.search(r"-?\d[\d.,]*", text)
    if not m:
        return None
    t = m.group(0).rstrip(".,")
    if "." in t and "," in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", t) else t.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3}){2,}", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def load_scorecard(path: Path) -> dict | None:
    """scorecard.json (sürüm 1 sözleşmesi); yoksa, bozuksa ya da `total` yoksa None."""
    try:
        card = json.loads(_read(path / "scorecard.json") or "null")
    except ValueError:
        return None
    if not isinstance(card, dict) or card.get("schema") != "scorecard" or not isinstance(card.get("total"), int):
        return None
    return card


def core_state(rows: list[dict], market: str = "us") -> str:
    """Çekirdek kalemlerin (fiyat, bilanço, gelir tablosu) durumu: 'yok' (tablo yok), 'asil' (en az biri asıl kaynaktan),
    'yedek' (hepsi yedek kaynaktan ya da hiç gelmemiş). BIST hissesinde asıl kaynak Borsa MCP'dir: kaynağında
    Borsa MCP geçmeyen (örn. yalnız "Yahoo") kalem yedek sayılır."""
    by = {r["item"]: r for r in rows}
    if not rows or not any(i in by for i in CORE_STATEMENTS):
        return "yok"
    for item in CORE_STATEMENTS:
        r = by.get(item)
        if r and not r["status"].startswith(("yok", "ulaşılamadı")) and "yedek" not in r["status"] and "yedeği" not in r["source"]                 and (market != "bist" or "Borsa MCP" in r["source"]):
            return "asil"
    return "yedek"


def _field(text: str, label: str) -> str | None:
    m = re.search(rf"^\*\*{re.escape(label)}\*\*:[ \t]*(.+?)[ \t]*$", text or "", re.MULTILINE)
    return m.group(1) if m else None


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _section(md: str, heading: str) -> list[str]:
    lines = md.splitlines()
    for i, ln in enumerate(lines):
        if ln.strip().startswith("## ") and ln.strip()[3:].strip() == heading:
            out = []
            for ln2 in lines[i + 1:]:
                if ln2.startswith("## "):
                    break
                out.append(ln2)
            return out
    return []


def parse_checks(md: str) -> list[str]:
    return [ln[2:].strip() for ln in _section(md, "Kontrol edilecekler") if ln.startswith("- ")]


def parse_coverage(md: str) -> list[dict]:
    rows = []
    for ln in _section(md, "Veri kapsamı"):
        if not ln.startswith("|") or ln.startswith("|---") or ln.startswith("| Veri kalemi"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) >= 3:
            rows.append({"item": cells[0], "source": cells[1], "status": cells[2]})
    return rows


def coverage_counts(rows: list[dict]) -> tuple[int, int]:
    backup = sum(1 for r in rows if "yedek" in r["status"] or "yedeği" in r["source"])
    missing = sum(1 for r in rows if r["status"].startswith(("yok", "ulaşılamadı")))
    return backup, missing


def parse_report(path: Path) -> dict | None:
    m = DIR_RE.match(path.name)
    if not m:
        return None
    created = datetime.strptime(m["day"] + m["hour"], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    md = _read(path / "complete_report.md")
    usage: dict = {}
    try:
        usage = json.loads(_read(path / "usage.json") or "{}")
    except ValueError:
        pass
    decision = _read(path / "5_portfolio" / "decision.md")
    trader = _read(path / "3_trading" / "trader.md")
    rating = _field(decision, "Rating")
    if not rating:
        mm = re.search(r"^- Rating:\s*(.+)$", md, re.MULTILINE)
        rating = mm.group(1).strip() if mm else None
    day = re.search(r"^- Analysis date:\s*(\S+)", md, re.MULTILINE)
    checks = parse_checks(md)
    coverage = parse_coverage(md)
    backup, missing = coverage_counts(coverage)
    models = None
    if usage.get("quick_think_llm") or usage.get("deep_think_llm"):
        quick, deep = usage.get("quick_think_llm"), usage.get("deep_think_llm")
        models = quick if quick == deep else f"hızlı {quick} / derin {deep}"
    card = load_scorecard(path)
    band = (card or {}).get("band_shown") if card else None
    return {
        "dir": path.name, "ticker": m["ticker"], "market": market_of(m["ticker"]), "created_at": created.isoformat(timespec="seconds"),
        "analysis_date": usage.get("analysis_date") or (day.group(1) if day else None),
        "rating": rating, "target": _num(_field(decision, "Price Target")), "stop": _num(_field(trader, "Stop Loss")),
        "entry": _num(_field(trader, "Entry Price")),
        "checks_count": len(checks), "checks": json.dumps(checks, ensure_ascii=False),
        "coverage": json.dumps(coverage, ensure_ascii=False), "backup_count": backup, "missing_count": missing,
        "tokens_in": usage.get("tokens_in"), "tokens_out": usage.get("tokens_out"), "seconds": usage.get("seconds"),
        "models": models, "quick_model": usage.get("quick_think_llm"), "deep_model": usage.get("deep_think_llm"),
        "mtime": (path / "complete_report.md").stat().st_mtime if (path / "complete_report.md").exists() else path.stat().st_mtime,
        "has_html": 1 if (path / "complete_report.html").exists() else 0,
        "stopped": 1 if usage.get("stopped_early") else 0,
        "parse_ver": PARSE_VER,
        "scorecard": json.dumps(card, ensure_ascii=False) if card else None,
        "sc_version": card.get("version") if card else None, "sc_total": card.get("total") if card else None,
        "sc_uncertainty": card.get("uncertainty") if card else None,
        "sc_band": (band or "Veri yetersiz") if card else None, "sc_conf": card.get("confidence") if card else None,
        "sc_agree": (card.get("agreement") or {}).get("label") if card else None,
    }


def scan(db: Database, reports_dir: Path) -> int:
    """Klasörü tarar; değişen/yeni raporları işler, silinenleri dizinden düşer. İşlenen sayıyı döndürür."""
    if not reports_dir.is_dir():
        return 0
    known = {r["dir"]: (r["mtime"], r["parse_ver"]) for r in db.all("SELECT dir, mtime, parse_ver FROM reports")}
    seen, n = set(), 0
    for p in sorted(reports_dir.iterdir()):
        if not p.is_dir() or not DIR_RE.match(p.name):
            continue
        seen.add(p.name)
        md = p / "complete_report.md"
        stamp = md.stat().st_mtime if md.exists() else p.stat().st_mtime
        if known.get(p.name) == (stamp, PARSE_VER):
            continue
        meta = parse_report(p)
        if not meta:
            continue
        cols = list(meta)       # track_mode (elle işaret) burada yok: yeniden okumada korunur
        sql = (f"INSERT INTO reports({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)}) "
               f"ON CONFLICT(dir) DO UPDATE SET " + ", ".join(f"{c}=excluded.{c}" for c in cols if c != "dir"))
        try:
            usage = json.loads(_read(p / "usage.json") or "{}")
        except ValueError:
            usage = {}
        extra = dbindex.extract(p, meta, load_scorecard(p), json.loads(meta["coverage"]), usage if isinstance(usage, dict) else {})
        with db.connect() as c:            # rapor satırı ve alt tabloları aynı işlemde
            c.execute(sql, [meta[c_] for c_ in cols])
            dbindex.store(c, p.name, extra, db.fts)
        n += 1
    for gone in set(known) - seen:
        with db.connect() as c:
            c.execute("DELETE FROM reports WHERE dir=?", (gone,))
            dbindex.drop(c, gone, db.fts)
    return n


def safe_path(reports_dir: Path, dirname: str, rel: str = "complete_report.html") -> Path | None:
    """Yalnız reports_dir altındaki, adı geçerli klasörlerin içindeki düz dosyalar; yol kaçışı None döner."""
    if not DIR_RE.match(dirname or ""):
        return None
    base = (reports_dir / dirname).resolve()
    root = reports_dir.resolve()
    if base.parent != root or not base.is_dir():
        return None
    target = (base / rel).resolve()
    if base not in target.parents or not target.is_file():
        return None
    return target


def row_dict(row) -> dict:
    d = dict(row)
    d["checks"] = json.loads(d.get("checks") or "[]")
    d["coverage"] = json.loads(d.get("coverage") or "[]")
    d["group"] = rating_group(d.get("rating"))
    d["group_label"] = GROUP_LABEL.get(d["group"], "–")
    try:
        d["scorecard"] = json.loads(d["scorecard"]) if d.get("scorecard") else None
    except ValueError:
        d["scorecard"] = None
    d["core"] = core_state(d["coverage"], d.get("market") or "us")
    return d


def list_reports(db: Database, ticker: str | None = None, market: str | None = None, group: str | None = None,
                 start: str | None = None, end: str | None = None, include_hidden: bool = False,
                 sort: str = "created_at", desc: bool = True, band: str | None = None, conf: str | None = None) -> list[dict]:
    where, params = [], []
    if not include_hidden:
        where.append("hidden=0")
    if ticker:
        where.append("ticker=?")
        params.append(ticker.upper())
    if market in ("bist", "us"):
        where.append("market=?")
        params.append(market)
    if start:
        where.append("substr(created_at,1,10)>=?")
        params.append(start)
    if end:
        where.append("substr(created_at,1,10)<=?")
        params.append(end)
    if band:
        where.append("sc_band=?")
        params.append(band)
    if conf:
        where.append("sc_conf=?")
        params.append(conf)
    col = sort if sort in {"created_at", "ticker", "rating", "target", "checks_count", "tokens_in", "seconds", "sc_total", "sc_band", "sc_conf"} else "created_at"
    sql = "SELECT * FROM reports" + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {col} {'DESC' if desc else 'ASC'}, dir DESC"
    rows = [row_dict(r) for r in db.all(sql, params)]
    if group in GROUP_ORDER:
        rows = [r for r in rows if r["group"] == group]
    return rows


def get_report(db: Database, dirname: str) -> dict | None:
    row = db.one("SELECT * FROM reports WHERE dir=?", (dirname,))
    return row_dict(row) if row else None


def set_track_mode(db: Database, dirname: str, mode: str | None) -> None:
    db.run("UPDATE reports SET track_mode=? WHERE dir=?", (mode if mode in ("exclude", "include") else None, dirname))


def set_hidden(db: Database, dirname: str, hidden: bool) -> None:
    db.run("UPDATE reports SET hidden=? WHERE dir=?", (1 if hidden else 0, dirname))
