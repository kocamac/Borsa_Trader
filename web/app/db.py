"""Tek SQLite dosyası: iş kuyruğu, koşu geçmişi, rapor dizini, hisse listesi, ayarlar, fiyat önbelleği."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL, market TEXT NOT NULL, analysis_date TEXT NOT NULL,
    options TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL,                 -- sirada | calisiyor | bitti | durduruldu | hata
    created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
    pid INTEGER, exit_code INTEGER, report_dir TEXT, error TEXT
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (
    dir TEXT PRIMARY KEY, ticker TEXT NOT NULL, market TEXT NOT NULL,
    created_at TEXT NOT NULL,             -- UTC, klasör adından
    analysis_date TEXT, rating TEXT, target REAL, stop REAL, entry REAL,
    checks_count INTEGER NOT NULL DEFAULT 0, checks TEXT NOT NULL DEFAULT '[]',
    coverage TEXT NOT NULL DEFAULT '[]', backup_count INTEGER NOT NULL DEFAULT 0, missing_count INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER, tokens_out INTEGER, seconds REAL, models TEXT, quick_model TEXT, deep_model TEXT,
    hidden INTEGER NOT NULL DEFAULT 0, mtime REAL NOT NULL DEFAULT 0, has_html INTEGER NOT NULL DEFAULT 0, stopped INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS reports_ticker ON reports(ticker, created_at);
CREATE TABLE IF NOT EXISTS symbols (
    code TEXT NOT NULL, market TEXT NOT NULL, name TEXT NOT NULL, fold_name TEXT NOT NULL,
    exchange TEXT, sector TEXT, type TEXT NOT NULL DEFAULT 'stock', active INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL, PRIMARY KEY (code, market)
);
CREATE INDEX IF NOT EXISTS symbols_code ON symbols(code);
CREATE TABLE IF NOT EXISTS symbol_updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT, market TEXT NOT NULL,
    ok INTEGER NOT NULL, count INTEGER, source TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS price_cache (
    symbol TEXT NOT NULL, day TEXT NOT NULL, start TEXT NOT NULL, series TEXT NOT NULL, PRIMARY KEY (symbol, day, start)
);
CREATE TABLE IF NOT EXISTS favorites (code TEXT NOT NULL, market TEXT NOT NULL, PRIMARY KEY (code, market));
-- Rapor kaynaklı tablolar: dosyalardan her zaman yeniden kurulabilir (reports.scan, PARSE_VER).
CREATE TABLE IF NOT EXISTS score_dimensions (
    dir TEXT NOT NULL, key TEXT NOT NULL, title TEXT, weight REAL, effective_weight REAL, score INTEGER,
    assessable INTEGER NOT NULL DEFAULT 1, contribution REAL, rationale TEXT, PRIMARY KEY (dir, key)
);
CREATE INDEX IF NOT EXISTS score_dimensions_key ON score_dimensions(key);
CREATE TABLE IF NOT EXISTS score_evidence (
    dir TEXT NOT NULL, dim_key TEXT NOT NULL, seq INTEGER NOT NULL, text TEXT, source TEXT, verified INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (dir, dim_key, seq)
);
CREATE TABLE IF NOT EXISTS report_sections (
    dir TEXT NOT NULL, section TEXT NOT NULL, title TEXT, body TEXT NOT NULL, chars INTEGER NOT NULL, PRIMARY KEY (dir, section)
);
CREATE TABLE IF NOT EXISTS report_metrics (
    dir TEXT NOT NULL, key TEXT NOT NULL, value REAL NOT NULL, raw TEXT, source TEXT NOT NULL, PRIMARY KEY (dir, key)
);
CREATE INDEX IF NOT EXISTS report_metrics_key ON report_metrics(key);
"""


# Eski veritabanlarına sonradan eklenen sütunlar: veri silinmez, yalnız ALTER TABLE ile eklenir.
MIGRATIONS = {
    "reports": {
        "parse_ver": "INTEGER NOT NULL DEFAULT 0",    # ayrıştırıcı sürümü: değişince rapor yeniden okunur
        "scorecard": "TEXT",                          # scorecard.json'un ham metni (dosya yoksa NULL)
        "sc_version": "INTEGER", "sc_total": "INTEGER", "sc_uncertainty": "INTEGER",
        "sc_band": "TEXT", "sc_conf": "TEXT", "sc_agree": "TEXT",
        "track_mode": "TEXT",                         # NULL: otomatik · 'exclude': elle çıkarıldı · 'include': elle dahil
    },
}


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.fts = False
        with self.connect() as c:
            c.executescript(SCHEMA)
            for table, cols in MIGRATIONS.items():
                have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                for name, decl in cols.items():
                    if name not in have:
                        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
            # Tam metin arama: sqlite derlemesinde FTS5 varsa dizin, yoksa LIKE ile aynı arayüz (dbindex.search).
            try:
                c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS sections_fts USING fts5(dir UNINDEXED, section UNINDEXED, body)")
                self.fts = True
                if (c.execute("SELECT 1 FROM sections_fts LIMIT 1").fetchone() is None
                        and c.execute("SELECT 1 FROM report_sections LIMIT 1").fetchone()):
                    from .textutil import fold
                    c.executemany("INSERT INTO sections_fts(dir,section,body) VALUES(?,?,?)",
                                  [(r[0], r[1], fold(r[2])) for r in c.execute("SELECT dir, section, body FROM report_sections").fetchall()])
            except sqlite3.OperationalError:
                self.fts = False

    @contextmanager
    def connect(self):
        with self._lock:
            conn = sqlite3.connect(self.path, timeout=30)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def all(self, sql: str, params=()) -> list[sqlite3.Row]:
        with self.connect() as c:
            return c.execute(sql, params).fetchall()

    def one(self, sql: str, params=()):
        with self.connect() as c:
            return c.execute(sql, params).fetchone()

    def run(self, sql: str, params=()) -> int:
        with self.connect() as c:
            return c.execute(sql, params).lastrowid

    # ---- ayarlar
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.run("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))
