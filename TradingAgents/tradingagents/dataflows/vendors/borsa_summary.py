"""Computed summaries for BIST financial statements: the code does the arithmetic, the model reads.

Borsa MCP sends the income statement and the cash flow *cumulative from the start of the year*
(Q2 = first six months, Q3 = nine months, Q4 = the year). Models given those columns compare nine
months with six, or subtract wrongly. This module turns the raw tables into the numbers an analyst
actually needs - single quarters, like-for-like comparisons with the same period of the year
before, trailing twelve months, margins and the balance-sheet headline items - and states them
in a block at the top of the tool's answer.

Row names are those of ``docs/borsa-mcp/ornek-yanitlar/statements_quarterly_all.txt``. A row that is
not in the table is reported as "hesaplanamadı"; nothing is guessed. Companies reporting under the
banking layout (UFRS) use other row names and therefore come out as "hesaplanamadı".

Amounts arrive in TRY and are shown in billions (milyar TRY).
"""

from __future__ import annotations

import re
from datetime import date, timedelta

HEADING = "## Hesaplanmış özet (kod tarafından üretildi; bu rakamları kullan, yeniden hesaplama)"

# (label shown, row names tried in order)
INCOME_ROWS = [
    ("Hasılat", ["Satış Gelirleri"]),
    ("Brüt kâr", ["BRÜT KAR (ZARAR)"]),
    ("Faaliyet kârı", ["FAALİYET KARI (ZARARI)"]),
    ("Ana ortaklık net kârı", ["Ana Ortaklık Payları"]),
]
CASHFLOW_ROWS = [
    ("İşletme nakit akışı", ["İşletme Faaliyetlerinden Kaynaklanan Net Nakit", "Operating Cash Flow"]),
    ("Yatırım harcaması (sabit sermaye)", ["Sabit Sermaye Yatırımları", "Capital Expenditure"]),
    ("Serbest nakit akımı (kaynağın tanımı)", ["Serbest Nakit Akım", "Free Cash Flow"]),
]
BALANCE_ROWS = [
    ("Toplam varlıklar", ["TOPLAM VARLIKLAR"]),
    ("Toplam özkaynak", ["Özkaynaklar"]),
    ("Ana ortaklığa ait özkaynak", ["Ana Ortaklığa Ait Özkaynaklar"]),
    ("Finansal borçlar (tablodaki tek satır; vade ayrımı yok)", ["Finansal Borçlar"]),
    ("Nakit ve nakit benzerleri", ["Nakit ve Nakit Benzerleri"]),
]
REVENUE = "Hasılat"
MARGINS = [("Brüt marj", "Brüt kâr"), ("Faaliyet marjı", "Faaliyet kârı"), ("Net marj (ana ortaklık)", "Ana ortaklık net kârı")]


def period_end(label: str) -> date | None:
    """``2026Q3`` -> 2026-09-30; ``2025`` -> 2025-12-31; ``2026-09-30`` as is; None when not a period."""
    try:
        return date.fromisoformat((label or "").strip()[:10])
    except ValueError:
        pass
    m = re.match(r"^\s*(\d{4})(?:\s*[-/]?\s*(?:Q([1-4])|(\d{1,2})))?\s*$", label or "")
    if not m:
        return None
    year = int(m.group(1))
    if m.group(2):
        month = int(m.group(2)) * 3
    elif m.group(3) and 1 <= int(m.group(3)) <= 12:
        month = int(m.group(3))
    else:
        month = 12
    first_of_next = date(year + (month == 12), month % 12 + 1, 1)
    return first_of_next - timedelta(days=1)


def _norm(text: str) -> str:
    return (text or "").strip().replace("İ", "i").replace("I", "ı").lower()


def _number(cell: str) -> float | None:
    try:
        value = float((cell or "").strip())
    except ValueError:
        return None
    return None if value != value else value   # "nan"


def _quarter(label: str) -> tuple[int, int] | None:
    """(year, quarter) for a column that ends on a quarter end, else None."""
    end = period_end(label)
    if end is None or end.month not in (3, 6, 9, 12):
        return None
    return end.year, end.month // 3


def _series(table: list[list[str]], names: list[str]) -> dict[tuple[int, int], float] | None:
    """``{(year, quarter): value}`` for the first row of ``table`` named like one of ``names``;
    None when the table has no such row."""
    wanted = {_norm(n) for n in names}
    header = table[0]
    for row in table[1:]:
        if row and _norm(row[0]) in wanted:
            out: dict[tuple[int, int], float] = {}
            for label, cell in zip(header[1:], row[1:]):
                key, value = _quarter(label), _number(cell)
                if key is not None and value is not None:
                    out[key] = value
            return out
    return None


def _bn(value: float | None) -> str:
    return "hesaplanamadı" if value is None else f"{value / 1e9:.1f}"


def _pct(new: float | None, old: float | None) -> str:
    if new is None or old is None:
        return "hesaplanamadı"
    if old == 0:
        return "n/a (önceki dönem 0)"
    if old < 0:
        return "n/a (önceki dönem negatif)"
    return f"{(new - old) / old * 100:+.1f}%"


def _ratio(num: float | None, den: float | None) -> str:
    if num is None or not den:
        return "hesaplanamadı"
    return f"{num / den * 100:.1f}%"


def _months(q: int) -> str:
    return "12A (yıl)" if q == 4 else f"{q * 3}A"


def _single(ytd: dict, y: int, q: int) -> float | None:
    """Value of one quarter from year-to-date figures; None unless both ends are there."""
    if q == 1:
        return ytd.get((y, 1))
    cur, prev = ytd.get((y, q)), ytd.get((y, q - 1))
    return None if cur is None or prev is None else cur - prev


def _ttm(ytd: dict, y: int, q: int) -> float | None:
    """Trailing twelve months ending at (y, q): last full year + this YTD - the same YTD a year ago."""
    if q == 4:
        return ytd.get((y, 4))
    parts = (ytd.get((y - 1, 4)), ytd.get((y, q)), ytd.get((y - 1, q)))
    return None if any(p is None for p in parts) else parts[0] + parts[1] - parts[2]


def _flow_block(table: list[list[str]], rows, quarterly: bool, what: str) -> list[str]:
    series = [(label, _series(table, names), names) for label, names in rows]
    present = [(label, s) for label, s, _ in series if s]
    lines: list[str] = []
    missing = [f"{label} ({names[0]})" for label, s, names in series if not s]
    if not present:
        return [f"{what}: hesaplanamadı (tabloda şu kalemler yok: {', '.join(missing)})"]
    latest = max(k for _, s in present for k in s)
    y, q = latest
    if not quarterly:
        # annual columns: one figure per year, so the like-for-like comparison is simply year on year
        lines.append(f"Son dönem: {y} (yıllık)")
        lines.append(f"Yıllık kıyas ({y} vs {y - 1}):")
        for label, s in present:
            lines.append(f"  {label}: {_bn(s.get((y, 4)))} vs {_bn(s.get((y - 1, 4)))} ({_pct(s.get((y, 4)), s.get((y - 1, 4)))})")
        lines += [f"  {label}: hesaplanamadı (kalem yok)" for label in missing]
        return lines

    lines.append(f"Son dönem: {y}Q{q} ({_months(q)} kümülatif). Birim: milyar TRY.")
    lines.append(f"Aynı dönem kıyası ({_months(q)} {y} vs {_months(q)} {y - 1}; yalnız aynı uzunluktaki dönemler):")
    for label, s in present:
        cur, prev = s.get((y, q)), s.get((y - 1, q))
        if prev is None:
            lines.append(f"  {label}: {_bn(cur)} | kıyas yok ({_months(q)} {y - 1} veride yok)")
        else:
            lines.append(f"  {label}: {_bn(cur)} vs {_bn(prev)} ({_pct(cur, prev)})")
    lines += [f"  {label}: hesaplanamadı (kalem yok)" for label in missing]

    # single quarters: the newest up to six that can be derived
    quarters = []
    ky, kq = y, q
    for _ in range(8):
        quarters.append((ky, kq))
        kq -= 1
        if kq == 0:
            ky, kq = ky - 1, 4
    quarters = [k for k in reversed(quarters) if any(_single(s, *k) is not None for _, s in present)][-6:]
    if quarters:
        lines.append("Tek çeyrek değerleri (kümülatiften farkla hesaplandı):")
        lines.append("  Kalem | " + " | ".join(f"{a}Q{b}" for a, b in quarters))
        for label, s in present:
            lines.append(f"  {label} | " + " | ".join(_bn(_single(s, *k)) for k in quarters))

    ttm = [(label, _ttm(s, y, q)) for label, s in present]
    if q == 4 or any(v is not None for _, v in ttm):
        lines.append(f"Son 12 ay (TTM, {y}Q{q} sonu): " + "; ".join(
            f"{label} {_bn(v) if v is not None else 'hesaplanamadı (bileşen eksik)'}" for label, v in ttm))
    else:
        lines.append(f"Son 12 ay (TTM): hesaplanamadı (bir önceki yılın tamamı ya da {_months(q)} {y - 1} dönemi veride yok)")
    return lines


def _margins(table: list[list[str]], quarterly: bool) -> list[str]:
    by_label = {label: _series(table, names) for label, names in INCOME_ROWS}
    revenue = by_label.get(REVENUE)
    if not revenue:
        return ["Marjlar: hesaplanamadı (hasılat satırı yok)"]
    y, q = max(revenue)
    periods = [(f"{_months(q)} {y}", (y, q)), (f"{_months(q)} {y - 1}", (y - 1, q))]
    if q != 4:
        periods.append((f"{y - 1} yıl", (y - 1, 4)))
    lines = ["Marjlar (" + " | ".join(name for name, _ in periods) + "):"]
    for title, item in MARGINS:
        s = by_label.get(item)
        if not s:
            lines.append(f"  {title}: hesaplanamadı (kalem yok)")
            continue
        lines.append(f"  {title}: " + " | ".join(_ratio(s.get(k), revenue.get(k)) for _, k in periods))
    return lines


def _balance_block(table: list[list[str]], quarterly: bool) -> list[str]:
    series = [(label, _series(table, names), names) for label, names in BALANCE_ROWS]
    found = [(label, s) for label, s, _ in series if s]
    if not found:
        return ["Bilanço özeti: hesaplanamadı (beklenen kalemler tabloda yok)"]
    y, q = max(k for _, s in found for k in s)
    prior_end = (y - 1, 4)
    lines = [f"Son dönem: {y}Q{q}. Birim: milyar TRY. Karşılaştırma: {y - 1} yıl sonu."]
    if q == 4:
        lines.append(f"(Son dönem yıl sonudur; {y - 1} yıl sonu bir önceki yıl.)")
    lines.append(f"  Kalem | {y}Q{q} | {y - 1}Q4 | değişim")
    for label, s, names in series:
        if not s:
            lines.append(f"  {label} | hesaplanamadı (kalem yok)")
        else:
            cur, prev = s.get((y, q)), s.get(prior_end)
            lines.append(f"  {label} | {_bn(cur)} | {_bn(prev)} | {_pct(cur, prev)}")
    return lines


def _family(raw: str | None) -> str:
    raw = (raw or "").strip().lower()
    return "isyatirim" if raw in ("borsapy", "isyatirim") else raw


def _latest_value(table: list[list[str]] | None, names: list[str]) -> tuple[tuple[int, int], float] | None:
    series = _series(table, names) if table and len(table) > 1 else None
    if not series:
        return None
    key = max(series)
    return key, series[key]


def _quarterly_block(table: list[list[str]], rows, what: str) -> list[str]:
    """A statement whose columns are single quarters (Yahoo's cash flow), not year-to-date figures:
    nothing is differenced; the quarters are shown as they are and the trailing twelve months are their sum."""
    present = [(label, s) for label, s in ((label, _series(table, names)) for label, names in rows) if s]
    if not present:
        return [f"{what}: hesaplanamadı (tabloda beklenen kalemler yok)"]
    y, q = max(k for _, s in present for k in s)
    keys = sorted({k for _, s in present for k in s})[-6:]
    lines = [f"Son dönem: {y}Q{q}. Birim: milyar TRY. Değerler TEK ÇEYREKTİR (kaynak Yahoo; yılbaşından kümülatif değildir).",
             "  Kalem | " + " | ".join(f"{a}Q{b}" for a, b in keys)]
    lines += [f"  {label} | " + " | ".join(_bn(s.get(k)) for k in keys) for label, s in present]
    last4 = [(y - (q - i < 1), (q - i - 1) % 4 + 1) for i in range(4)]
    ttm = []
    for label, s in present:
        vals = [s.get(k) for k in last4]
        ttm.append(f"{label} " + (_bn(sum(vals)) if None not in vals else "hesaplanamadı (dört çeyrek yok)"))
    lines.append(f"Son 12 ay (TTM, {y}Q{q} sonu; son dört çeyreğin toplamı): " + "; ".join(ttm))
    return lines


def _cross_table_note(tables: dict, sources: dict) -> list[str]:
    """When the three tables did not all come from one source: say whether a ratio that crosses tables
    (free cash flow margin = free cash flow / revenue) may be formed. It is formed only when the net profit of
    the balance sheet and of the income statement agree (units and period base are then the same) and the cash flow
    is year-to-date like the income statement; otherwise it is left out and the reason is written."""
    families = {k: _family(v) for k, v in sources.items() if k in tables}
    if len(set(families.values())) <= 1:
        return []
    head = "Kaynaklar karışık: tablolar arası türetilen oran (serbest nakit akışı marjı) yalnız birim ve dönem tabanı tutarlıysa üretilir."
    if families.get("cashflow") == "yfinance":
        return [head, "  Serbest nakit akışı marjı: üretilmedi (nakit akışı Yahoo'dan çeyreklik, gelir tablosu yılbaşından kümülatif: dönem tabanları farklı)."]
    bal = _latest_value(tables.get("balance"), ["Dönem Net Kar/Zararı"])
    inc = _latest_value(tables.get("income"), ["Ana Ortaklık Payları"])
    if not bal or not inc or bal[0] != inc[0] or abs(bal[1] - inc[1]) > 0.01 * max(abs(bal[1]), abs(inc[1]), 1.0):
        return [head, "  Serbest nakit akışı marjı: üretilmedi (net kâr bilançoda ve gelir tablosunda tutmadığı için birim ve dönem tutarlılığı doğrulanamadı)."]
    fcf = _latest_value(tables.get("cashflow"), CASHFLOW_ROWS[2][1])
    rev = _series(tables["income"], INCOME_ROWS[0][1])
    if not fcf or not rev or fcf[0] not in rev or not rev[fcf[0]]:
        return [head, "  Serbest nakit akışı marjı: üretilmedi (serbest nakit akımı ya da hasılat aynı dönem için yok)."]
    y, q = fcf[0]
    return [head, f"  Serbest nakit akışı marjı ({y}Q{q}, {_months(q)} kümülatif): {_ratio(fcf[1], rev[fcf[0]])} "
                  "(net kâr iki tabloda tuttuğu için birimler tutarlı)."]


def build(kind: str, tables: dict, quarterly: bool, sources: dict | None = None) -> str:
    """The summary block for one statement (``balance`` / ``income`` / ``cashflow``), headed by
    :data:`HEADING`. Always returns a block; what cannot be computed says so.

    ``sources`` (kind -> the server's source name for that table) is optional: without it, or when every table
    came from İş Yatırım, the block is what it always was. With a table from Yahoo or Mynet it adds what
    that source needs: Yahoo's cash flow is quarterly (not year-to-date), and a mixed set gets the cross-table note."""
    table = tables.get(kind)
    if not table or len(table) < 2:
        return ""
    sources = sources or {}
    if kind == "cashflow" and _family(sources.get("cashflow")) == "yfinance":
        lines = _quarterly_block(table, CASHFLOW_ROWS, "Nakit akışı") + _cross_table_note(tables, sources)
        note = "Nakit akışı sütunları Yahoo'dan çeyreklik değerlerdir (yılbaşından kümülatif değil)."
        return "\n".join([HEADING, note, *lines]) + "\n"
    if kind == "income":
        lines = _flow_block(table, INCOME_ROWS, quarterly, "Gelir tablosu") + _margins(table, quarterly)
        note = ("Gelir tablosu sütunları yılbaşından kümülatiftir; aşağıdaki tek çeyrek ve kıyas "
                "değerleri bunun hesabıdır.")
    elif kind == "cashflow":
        lines = _flow_block(table, CASHFLOW_ROWS, quarterly, "Nakit akışı") + _cross_table_note(tables, sources)
        note = "Nakit akışı sütunları yılbaşından kümülatiftir."
    elif kind == "balance":
        lines = _balance_block(table, quarterly)
        note = "Bilanço anlık değerdir (kümülatif değil)."
    else:
        return ""
    return "\n".join([HEADING, note, *lines]) + "\n"
