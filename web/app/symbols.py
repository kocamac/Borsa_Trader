"""Hisse listesi: BIST (Borsa MCP, BIST TÜM endeksi bileşenleri) ve ABD (Nasdaq Trader + SEC).

Kaynaklar canlı doğrulandı (docs/web/RAPOR_WEB.md). Güncelleme başarısız olursa eski liste kalır;
listeden kalkan hisse silinmez, active=0 olur.
"""

from __future__ import annotations

import io
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable

from .db import Database
from .textutil import fold, utcnow_iso

CODE_RE = re.compile(r"^[A-Z0-9.^=\-]{1,15}$")
MIN_BIST = 300          # bundan küçük bir BIST listesi "başarısız" sayılır
MIN_US = 3000
STALE_DAYS = 30
MANUAL_COOLDOWN = timedelta(hours=1)
SEARCH_LIMIT = 20

# Sektör endeksleri: ilk eşleşen kazanır (özelden genele). Erişilemeyen endeks atlanır.
BIST_SECTOR_INDICES = [
    ("XBANK", "Bankacılık"), ("XHOLD", "Holding ve yatırım"), ("XGMYO", "Gayrimenkul yatırım ortaklığı"),
    ("XSGRT", "Sigorta"), ("XFINK", "Finansal kiralama ve faktoring"), ("XGIDA", "Gıda ve içecek"),
    ("XELKT", "Elektrik"), ("XUTEK", "Teknoloji"), ("XILTM", "İletişim"), ("XTEKS", "Tekstil ve deri"),
    ("XKMYA", "Kimya, petrol, plastik"), ("XMANA", "Metal ana sanayi"), ("XMESY", "Metal eşya ve makine"),
    ("XTAST", "Taş ve toprak"), ("XINSA", "İnşaat"), ("XULAS", "Ulaştırma"), ("XTRZM", "Turizm"),
    ("XTCRT", "Ticaret"), ("XSPOR", "Spor"), ("XMADN", "Madencilik"), ("XORMN", "Orman ve kâğıt"),
    ("XUSIN", "Sınai"), ("XUHIZ", "Hizmet"), ("XUMAL", "Mali"),
]


def parse_tsv_section(text: str, heading: str) -> list[list[str]]:
    """``## heading`` altındaki ilk ```tsv bloğu; ilk satır başlık."""
    lines = (text or "").splitlines()
    for i, ln in enumerate(lines):
        if ln.strip() == f"## {heading}":
            rows, inside = [], False
            for ln2 in lines[i + 1:]:
                if ln2.startswith("```tsv"):
                    inside = True
                elif ln2.startswith("```") and inside:
                    return rows
                elif inside:
                    rows.append(ln2.split("\t"))
                elif ln2.startswith("## "):
                    break
    return []


def parse_nasdaq_dir(nasdaq: str, other: str) -> list[dict]:
    out: dict[str, dict] = {}

    def add(code, name, exchange, etf, test):
        if test == "Y" or not code or code.startswith("File Creation"):
            return
        code = code.strip().upper().replace(".", "-")
        if "$" in code or not CODE_RE.match(code):
            return
        low = name.lower()
        typ = "etf" if etf == "Y" else ("other" if re.search(r"warrant|\bunits?\b|\brights?\b|preferred|notes due|depositary shares", low) else "stock")
        out.setdefault(code, {"code": code, "name": name.strip(), "exchange": exchange, "type": typ})

    for ln in io.StringIO(nasdaq).read().splitlines()[1:]:
        p = ln.split("|")
        if len(p) >= 7:                      # Symbol|Name|Category|Test|Status|Lot|ETF|NextShares
            add(p[0], p[1], "NASDAQ", p[6], p[3])
    exch = {"N": "NYSE", "A": "NYSE American", "P": "NYSE Arca", "Z": "Cboe BZX", "V": "IEX"}
    for ln in io.StringIO(other).read().splitlines()[1:]:
        p = ln.split("|")
        if len(p) >= 7:                      # ACT Symbol|Name|Exchange|CQS|ETF|Lot|Test|NASDAQ Symbol
            add(p[0], p[1], exch.get(p[2], p[2]), p[4], p[6])
    return list(out.values())


def parse_sec(text: str) -> list[dict]:
    import json

    out = []
    for e in json.loads(text).values():
        code = str(e.get("ticker", "")).upper()
        if CODE_RE.match(code):
            out.append({"code": code, "name": str(e.get("title", "")).strip(), "exchange": None, "type": "stock"})
    return out


class SymbolStore:
    def __init__(self, db: Database):
        self.db = db
        self._lock = threading.Lock()

    # ------------------------------------------------------------ durum
    def counts(self) -> dict:
        rows = self.db.all("SELECT market, COUNT(*) n FROM symbols WHERE active=1 GROUP BY market")
        c = {"bist": 0, "us": 0}
        c.update({r["market"]: r["n"] for r in rows})
        return c

    def last_updates(self) -> dict:
        out = {}
        for m in ("bist", "us"):
            ok = self.db.one("SELECT * FROM symbol_updates WHERE market=? AND ok=1 ORDER BY id DESC LIMIT 1", (m,))
            last = self.db.one("SELECT * FROM symbol_updates WHERE market=? ORDER BY id DESC LIMIT 1", (m,))
            out[m] = {"ok": dict(ok) if ok else None, "last": dict(last) if last else None}
        return out

    def is_stale(self, market: str, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        ok = self.db.one("SELECT finished_at FROM symbol_updates WHERE market=? AND ok=1 ORDER BY id DESC LIMIT 1", (market,))
        if not ok or not self.counts().get(market):
            return True
        return now - datetime.fromisoformat(ok["finished_at"]) > timedelta(days=STALE_DAYS)

    def manual_allowed(self, now: datetime | None = None) -> tuple[bool, int]:
        """(izinli mi, kalan saniye): elle güncelleme 1 saatte en fazla 1 kez."""
        now = now or datetime.now(timezone.utc)
        marker = self.db.get_setting("symbols_manual_at")
        if not marker:
            return True, 0
        wait = datetime.fromisoformat(marker) + MANUAL_COOLDOWN - now
        return (wait.total_seconds() <= 0), max(0, int(wait.total_seconds()))

    def mark_manual(self, now: datetime | None = None) -> None:
        self.db.set_setting("symbols_manual_at", (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"))

    # --------------------------------------------------------- yazma
    def replace_market(self, market: str, rows: list[dict], minimum: int) -> int:
        if len(rows) < minimum:
            raise ValueError(f"{market}: yalnızca {len(rows)} satır geldi (en az {minimum} beklenir); eski liste korunuyor")
        now = utcnow_iso()
        with self.db.connect() as c:
            seen = set()
            for r in rows:
                seen.add(r["code"])
                c.execute(
                    "INSERT INTO symbols(code, market, name, fold_name, exchange, sector, type, active, updated_at) "
                    "VALUES(?,?,?,?,?,?,?,1,?) ON CONFLICT(code, market) DO UPDATE SET name=excluded.name, "
                    "fold_name=excluded.fold_name, exchange=excluded.exchange, sector=COALESCE(excluded.sector, sector), "
                    "type=excluded.type, active=1, updated_at=excluded.updated_at",
                    (r["code"], market, r["name"], fold(r["name"]), r.get("exchange"), r.get("sector"), r.get("type", "stock"), now))
            for row in c.execute("SELECT code FROM symbols WHERE market=? AND active=1", (market,)).fetchall():
                if row["code"] not in seen:
                    c.execute("UPDATE symbols SET active=0, updated_at=? WHERE code=? AND market=?", (now, row["code"], market))
        return len(rows)

    def _log(self, market, started, ok, count, source, error=None):
        self.db.run("INSERT INTO symbol_updates(started_at, finished_at, market, ok, count, source, error) VALUES(?,?,?,?,?,?,?)",
                    (started, utcnow_iso(), market, 1 if ok else 0, count, source, (error or "")[:400] or None))

    # ------------------------------------------------------ güncelleme
    def update_us(self, fetch_text: Callable[[str], str]) -> dict:
        started = utcnow_iso()
        source = "Nasdaq Trader (nasdaqlisted + otherlisted) + SEC company_tickers"
        try:
            rows = parse_nasdaq_dir(fetch_text("https://www.nasdaqtrader.com/dynamic/symdir/nasdaqlisted.txt"),
                                    fetch_text("https://www.nasdaqtrader.com/dynamic/symdir/otherlisted.txt"))
            have = {r["code"] for r in rows}
            try:                                   # SEC yalnız eksikleri tamamlar; erişilemezse Nasdaq listesiyle yetinilir
                rows += [r for r in parse_sec(fetch_text("https://www.sec.gov/files/company_tickers.json")) if r["code"] not in have]
            except Exception:                      # noqa: BLE001
                source = "Nasdaq Trader (SEC erişilemedi)"
            n = self.replace_market("us", rows, MIN_US)
            self._log("us", started, True, n, source)
            return {"market": "us", "ok": True, "count": n, "source": source}
        except Exception as exc:                   # noqa: BLE001
            self._log("us", started, False, None, source, str(exc))
            return {"market": "us", "ok": False, "error": str(exc)}

    def update_bist(self, call_tool: Callable[[str, dict], str]) -> dict:
        started = utcnow_iso()
        source = "Borsa MCP get_index_data(XUTUM, bileşenler)"
        try:
            text = call_tool("get_index_data", {"code": "XUTUM", "market": "bist", "include_components": True})
            comp = parse_tsv_section(text, "components")
            rows = [{"code": r[0].strip().upper(), "name": r[1].strip(), "exchange": "BIST", "type": "stock"}
                    for r in comp[1:] if len(r) >= 2 and CODE_RE.match(r[0].strip().upper())]
            sector: dict[str, str] = {}
            for index, label in BIST_SECTOR_INDICES:
                try:
                    part = parse_tsv_section(call_tool("get_index_data", {"code": index, "market": "bist", "include_components": True}), "components")
                except Exception:                  # noqa: BLE001  (bir sektör endeksi gelmezse sektör boş kalır)
                    continue
                for r in part[1:]:
                    sector.setdefault(r[0].strip().upper(), label)
            for r in rows:
                r["sector"] = sector.get(r["code"])
            n = self.replace_market("bist", rows, MIN_BIST)
            self._log("bist", started, True, n, source)
            return {"market": "bist", "ok": True, "count": n, "source": source}
        except Exception as exc:                   # noqa: BLE001
            self._log("bist", started, False, None, source, str(exc))
            return {"market": "bist", "ok": False, "error": str(exc)}

    # ----------------------------------------------------------- arama
    def search(self, query: str, market: str = "all", limit: int = SEARCH_LIMIT) -> list[dict]:
        q = fold(query)
        if not q:
            return []
        limit = max(1, min(int(limit), SEARCH_LIMIT))
        qc = q.upper()
        like_esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where = ["active=1"]
        named_market = market if market in ("bist", "us") else None
        if named_market:
            where.append("market=:mk")
        rank = ("CASE WHEN code=:qc THEN 0 WHEN code LIKE :qc_p ESCAPE '\\' THEN 1 WHEN fold_name LIKE :q_p ESCAPE '\\' THEN 2 "
                "WHEN fold_name LIKE :q_w ESCAPE '\\' THEN 3 ELSE 4 END")
        sql = (f"SELECT code, market, name, exchange, sector, type, {rank} AS rk FROM symbols WHERE " + " AND ".join(where) +
               " AND (code=:qc OR code LIKE :qc_p ESCAPE '\\' OR (type<>'other' AND fold_name LIKE :q_c ESCAPE '\\')) "
               "ORDER BY rk, CASE market WHEN 'bist' THEN 0 ELSE 1 END, length(code), code LIMIT :lim")
        named = {"qc": qc, "qc_p": qc.replace("%", "\\%").replace("_", "\\_") + "%", "q_p": like_esc + "%",
                 "q_w": "% " + like_esc + "%", "q_c": "%" + like_esc + "%", "lim": limit}
        if named_market:
            named["mk"] = named_market
        with self.db.connect() as c:
            rows = c.execute(sql, named).fetchall()
        return [{k: r[k] for k in ("code", "market", "name", "exchange", "sector", "type")} for r in rows]

    def get(self, code: str, market: str):
        r = self.db.one("SELECT * FROM symbols WHERE code=? AND market=?", (code, market))
        return dict(r) if r else None


def analysis_symbol(code: str, market: str) -> str:
    code = code.strip().upper()
    if market == "bist" and "." not in code:
        return f"{code}.IS"
    return code


def split_symbol(symbol: str) -> tuple[str, str]:
    """'KCHOL.IS' -> ('KCHOL', 'bist'); 'NVDA' -> ('NVDA', 'us')."""
    s = symbol.upper()
    return (s[:-3], "bist") if s.endswith(".IS") else (s, "us")
