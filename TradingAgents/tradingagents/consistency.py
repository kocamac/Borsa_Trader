"""Consistency checks on a finished run, done by code (no model).

They only *flag*: the box "Kontrol edilecekler" at the top of the report lists what a reader should
look at twice. The decision is never changed.

Trader and portfolio-manager levels are read from the fixed lines the schemas render
(``**Stop Loss**: 190.0``, ``**Price Target**: 215.0``, ``tradingagents.agents.schemas``); the run state
keeps only that rendering. Prose is never mined for numbers: a line that is absent, says "not
provided" or does not hold a plain number is simply not checked.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date

TARGET_MAX_GAP_PCT = 40.0    # a target further than this from the price is flagged whatever the rating
HOLD_MAX_GAP_PCT = 15.0      # a neutral rating with a target further than this is flagged
NEUTRAL_RATINGS = {"hold", "neutral"}
_MODEL_CUES = re.compile(r"dcf|içsel değer|intrinsic|iskonto", re.IGNORECASE)
DATA_REPORT_KEYS = ("fundamentals_report", "market_report", "news_report", "sentiment_report")
LONG_ACTIONS = {"buy", "hold", "overweight"}
SHORT_ACTIONS = {"sell", "underweight"}

# What the report's "Veri kapsamı" calls the core items (tradingagents.dataflows.coverage.ITEMS).
CORE_ITEMS = ("Fiyat verisi (OHLCV)", "Şirket profili ve oranlar", "Bilanço", "Gelir tablosu", "Nakit akışı")

_MONTHS = {
    "ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8,
    "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9,
    "oct": 10, "nov": 11, "dec": 12,
}
_DMY = re.compile(r"\b(\d{1,2})\s+(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?\s+(20\d{2})\b",
                  re.IGNORECASE)
_ISO = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
# A sentence about something scheduled or projected may name a future date legitimately.
_FORWARD_CUES = (
    "hedef", "bekleniyor", "beklenen", "beklenti", "planlan", "yapılacak", "açıklanacak", "gelecek",
    "vade", "tahmin", "senaryo", "projeksiyon", "takvim", "son tarih", "genel kurul", "temettü",
    "expected", "target", "scheduled", "will ", "forecast", "next ", "upcoming", "deadline", "ex-dividend",
    "outlook", "guidance", "due ",
)


def _field(text: str, label: str) -> str | None:
    m = re.search(rf"^\*\*{re.escape(label)}\*\*:[ \t]*(.+?)[ \t]*$", text or "", re.MULTILINE)
    return m.group(1) if m else None


def _plain_number(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value.strip())
    except ValueError:
        return None


def last_close(stock_data: str) -> float | None:
    """The last close in a vendor's ``get_stock_data`` CSV (header-driven), or None."""
    lines = [ln for ln in (stock_data or "").splitlines() if ln.strip() and not ln.startswith("#")]
    for i, ln in enumerate(lines):
        if ln.lower().startswith("date,"):
            rows = list(csv.reader(io.StringIO("\n".join(lines[i:]))))
            header = [h.strip().lower() for h in rows[0]]
            if "close" not in header or len(rows) < 2:
                return None
            try:
                return float(rows[-1][header.index("close")])
            except (ValueError, IndexError):
                return None
    return None


def _levels(final_state: dict, price: float | None) -> list[str]:
    out: list[str] = []
    trader = final_state.get("trader_investment_plan") or ""
    action = (_field(trader, "Action") or "").strip().lower()
    entry = _plain_number(_field(trader, "Entry Price"))
    stop = _plain_number(_field(trader, "Stop Loss"))
    if stop is not None and action in LONG_ACTIONS | SHORT_ACTIONS:
        long = action in LONG_ACTIONS
        if long:
            if entry is not None and stop >= entry:
                out.append(f"Trader '{action}' derken stop-loss ({stop:g}) giriş fiyatına ({entry:g}) eşit ya da ondan yüksek; "
                           "alım/tutma için stop girişin altında olmalı.")
            if price is not None and stop >= price:
                out.append(f"Trader '{action}' derken stop-loss ({stop:g}) güncel fiyata ({price:g}) eşit ya da ondan yüksek; "
                           "alım/tutma için stop fiyatın altında olmalı.")
        else:
            if entry is not None and stop <= entry:
                out.append(f"Trader '{action}' derken stop-loss ({stop:g}) giriş fiyatının ({entry:g}) altında ya da eşit; "
                           "satış için stop girişin üstünde olmalı.")
            if price is not None and stop <= price:
                out.append(f"Trader '{action}' derken stop-loss ({stop:g}) güncel fiyatın ({price:g}) altında ya da eşit; "
                           "satış için stop fiyatın üstünde olmalı.")
    decision = final_state.get("final_trade_decision") or ""
    rating = (_field(decision, "Rating") or "").strip().lower()
    target = _plain_number(_field(decision, "Price Target"))
    if target is not None and price is not None:
        if rating in ("buy", "overweight") and target <= price:
            out.append(f"Portföy yöneticisi '{rating}' derken hedef fiyat ({target:g}) güncel fiyatın ({price:g}) altında ya da eşit.")
        elif rating in SHORT_ACTIONS and target >= price:
            out.append(f"Portföy yöneticisi '{rating}' derken hedef fiyat ({target:g}) güncel fiyatın ({price:g}) üstünde ya da eşit.")
    return out


def _statement_source_name(row: dict) -> str:
    text = f"{row.get('status', '')} {row.get('source', '')}"
    if "ikinci kaynak" in text:
        return "Mynet"
    if "yedek" in text:
        return "Yahoo"
    return "İş Yatırım"


def _mixed_statement_sources(rows: dict) -> list[str]:
    """One line when the balance sheet, income statement and cash flow did not all come from the same source."""
    parts = {item: _statement_source_name(rows[item]) for item in ("Bilanço", "Gelir tablosu", "Nakit akışı")
             if item in rows and not str(rows[item].get("status", "")).startswith(("ulaşılamadı", "yok"))}
    if len(set(parts.values())) <= 1:
        return []
    detail = "; ".join(f"{item.lower()}: {name}" for item, name in parts.items())
    return [f"Mali tablolar karışık kaynaktan geldi ({detail}) — kaynaklar karışık, tablolar arası oranlar dikkatle okunmalı."]


def _coverage(final_state: dict, ticker: str) -> list[str]:
    rows = {r.get("item"): r for r in (final_state.get("data_coverage") or [])}
    bist = (ticker or "").upper().endswith(".IS")
    out: list[str] = []
    for item in CORE_ITEMS:
        row = rows.get(item)
        if not row:
            continue
        status, source = str(row.get("status", "")), str(row.get("source", ""))
        if status.startswith(("ulaşılamadı", "yok")):
            out.append(f"{item}: veri gelmedi ({status}; denenen: {source}). Bu kaleme dayanan yorumlar eksik veriyle yazıldı.")
        elif "ikinci kaynak" in status or "ikinci kaynak" in source:
            out.append(f"{item}: İş Yatırım yerine Mynet'ten geldi (ikinci kaynak; birincil değil).")
        elif "yedek" in status or "yedeği" in source:
            out.append(f"{item}: yedek kaynaktan geldi ({source}).")
        elif bist and not source.startswith("Borsa MCP"):
            out.append(f"{item}: Borsa MCP yerine {source} kaynağından geldi.")
    out += _mixed_statement_sources(rows)
    macro = rows.get("Makro göstergeler")
    if macro and "kısmen" in str(macro.get("status", "")):
        missing = list(dict.fromkeys(macro.get("missing") or []))
        out.append("Makro göstergelerin bir kısmı alınamadı" + (f": {', '.join(missing)}" if missing else "")
                   + "; bu göstergelere dayanan yorumları eksik veriyle yazıldı say.")
    if macro and str(macro.get("status", "")).startswith(("ulaşılamadı", "yok")):
        out.append("Makro bölümü veri olmadan yazıldı (makro göstergeler alınamadı); oradaki faiz/enflasyon/kur yorumlarına güvenme.")
    return out


def _prices(final_state: dict, price: float | None) -> list[str]:
    """The portfolio manager's target against the current price and the rating."""
    decision = final_state.get("final_trade_decision") or ""
    rating = (_field(decision, "Rating") or "").strip().lower()
    target = _plain_number(_field(decision, "Price Target"))
    if target is None or not price:
        return []
    gap = (target / price - 1) * 100
    out: list[str] = []
    if abs(gap) > TARGET_MAX_GAP_PCT:
        out.append(f"Hedef fiyat ({target:g}) güncel fiyattan ({price:g}) %{gap:+.0f} uzakta (sınır ±%{TARGET_MAX_GAP_PCT:g}); "
                   "hedefin dayanağını kontrol et.")
    elif rating in NEUTRAL_RATINGS and abs(gap) > HOLD_MAX_GAP_PCT:
        out.append(f"Hold ile hedef fiyat uyumsuz: hedef {target:g}, güncel fiyat {price:g} (%{gap:+.0f}; nötr karar için sınır ±%{HOLD_MAX_GAP_PCT:g}).")
    for line in "\n".join(str(final_state.get(k) or "") for k in DATA_REPORT_KEYS).splitlines():
        if not _MODEL_CUES.search(line):
            continue
        if any(_plain_number(m.group(0).replace(",", ".")) == target for m in re.finditer(r"\d+(?:[.,]\d+)?", line)):
            out.append(f"Hedef fiyat ({target:g}) veri raporlarında bir model çıktısıyla (otomatik DCF/içsel değer) birebir "
                       "aynı; hedefin kendi analizinden değil bir araç çıktısından geldiği olası.")
            break
    return out


def _unread_news(final_state: dict) -> list[str]:
    items = [n.split(": ", 1)[1] for n in (final_state.get("data_notes") or []) if n.startswith("KAP bildirimi içeriği okunmadan: ")]
    if not items:
        return []
    shown = "; ".join(items[:5]) + (f"; (+{len(items) - 5} bildirim daha)" if len(items) > 5 else "")
    return [f"Şu bildirimlerin içeriği okunmadan yorum yapıldı: {shown}."]


def _future_dates(final_state: dict, trade_date: str) -> list[str]:
    from tradingagents.reporting import _report_parts   # late: reporting imports this module

    try:
        today = date.fromisoformat(trade_date)
    except (TypeError, ValueError):
        return []
    out: list[str] = []
    seen: set[tuple[str, str]] = set()
    for _heading, _folder, written in _report_parts(final_state):
        for agent, _filename, text in written:
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", str(text)):
                low = sentence.lower()
                if any(cue in low for cue in _FORWARD_CUES):
                    continue
                found: list[date | None] = []
                for m in _ISO.finditer(sentence):
                    try:
                        found.append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
                    except ValueError:
                        pass
                for m in _DMY.finditer(sentence):
                    found.append(_safe_date(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1))))
                for d in found:
                    if d is not None and d > today and (agent, d.isoformat()) not in seen:
                        seen.add((agent, d.isoformat()))
                        snippet = sentence.strip()
                        snippet = snippet if len(snippet) <= 140 else snippet[:140] + "…"
                        out.append(f"{agent}: analiz tarihinden ({trade_date}) sonraki bir tarih veri gibi geçiyor "
                                   f"({d.isoformat()}): \"{snippet}\"")
                        if len(out) >= 5:
                            return out
    return out


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def run_checks(final_state: dict, ticker: str, trade_date: str, price: float | None = None) -> list[str]:
    """The findings for a finished run, in reading order; an empty list means nothing was flagged."""
    return (_levels(final_state, price) + _prices(final_state, price) + _coverage(final_state, ticker)
            + _unread_news(final_state) + _future_dates(final_state, trade_date))


def as_markdown(findings: list[str] | None) -> str:
    """The "Kontrol edilecekler" box; "" when the checks did not run (``findings`` is None)."""
    if findings is None:
        return ""
    head = "## Kontrol edilecekler\n\n"
    if not findings:
        return head + "Otomatik kontrollerde işaretlenen madde yok.\n\n"
    return head + "Kod tarafından yapılan otomatik kontroller; karar değiştirilmedi, yalnız işaretlendi:\n\n" + \
        "\n".join(f"- {f}" for f in findings) + "\n\n"
