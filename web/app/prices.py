"""Fiyat kaynağı: mevcut satıcı zinciri (get_stock_data); günlük önbellek SQLite'ta tutulur.

Karar takibi bir ``PriceProvider`` ister (``closes(symbol, start, end)``); testler sahte sağlayıcı verir.
"""

from __future__ import annotations

import csv
import io
import json
import threading
from datetime import date, timedelta
from typing import Protocol

from .db import Database
from .textutil import today_istanbul

Series = list[tuple[date, float]]
BENCHMARKS = {"bist": "XU100.IS", "us": "SPY"}
USDTRY = "USDTRY=X"


class PriceProvider(Protocol):
    def closes(self, symbol: str, start: date, end: date) -> Series | None: ...


def parse_closes(text: str) -> Series:
    """get_stock_data CSV'sinden (başlık satırı ``Date,...``) (tarih, kapanış) çiftleri."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip() and not ln.startswith("#")]
    for i, ln in enumerate(lines):
        if ln.lower().startswith("date,"):
            rows = list(csv.reader(io.StringIO("\n".join(lines[i:]))))
            header = [h.strip().lower() for h in rows[0]]
            if "close" not in header:
                return []
            di, ci = header.index("date"), header.index("close")
            out: Series = []
            for r in rows[1:]:
                try:
                    out.append((date.fromisoformat(r[di].strip()[:10]), float(r[ci])))
                except (ValueError, IndexError):
                    continue
            return sorted(out)
    return []


class VendorPrices:
    """``route_to_vendor('get_stock_data', ...)`` üzerinden; (sembol, gün, başlangıç) başına günlük önbellek."""

    def __init__(self, db: Database, fetch=None):
        self.db = db
        self._fetch = fetch
        self._lock = threading.Lock()

    def _vendor(self, symbol: str, start: date, end: date) -> str:
        if self._fetch:
            return self._fetch(symbol, start.isoformat(), end.isoformat())
        from tradingagents.dataflows.router import route_to_vendor     # TradingAgents imajında vardır

        return route_to_vendor("get_stock_data", symbol, start.isoformat(), end.isoformat())

    def closes(self, symbol: str, start: date, end: date) -> Series | None:
        today = today_istanbul().isoformat()
        row = self.db.one("SELECT series FROM price_cache WHERE symbol=? AND day=? AND start<=? ORDER BY start LIMIT 1",
                          (symbol, today, start.isoformat()))
        if row:
            data = json.loads(row["series"])
            return [(date.fromisoformat(d), c) for d, c in data] or None
        with self._lock:
            try:
                series = parse_closes(self._vendor(symbol, start, end))
            except Exception:                      # noqa: BLE001  (fiyat gelmezse satır "veri yok" olur)
                series = []
        # Boş yanıt da bugün için saklanır: aynı gün tekrar tekrar kaynağa gidilmesin.
        self.db.run("INSERT OR REPLACE INTO price_cache(symbol, day, start, series) VALUES(?,?,?,?)",
                    (symbol, today, start.isoformat(), json.dumps([(d.isoformat(), c) for d, c in series])))
        return series or None
