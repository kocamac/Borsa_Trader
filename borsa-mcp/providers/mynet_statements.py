"""Mynet Finans balance sheet / income statement -> the server's common statement table.

Borsapy (İş Yatırım) is the primary statement source. When it fails or is too slow the server asks
Mynet for the balance sheet and the income statement (Mynet has no cash flow page). This module is
the pure part of that: parse Mynet's pages, translate their rows into the primary source's row names,
and build the ``{"Kalem": ..., "<period>": value}`` table the rest of the server already understands.
Nothing here touches the network.

What was measured (see gelistirme/RAPOR_MYNET_YEDEK.md): for non-financial companies Mynet's
figures equal İş Yatırım's to the lira, in full TRY, income statement cumulative from the start of
the year (the same convention borsapy uses). Three differences are handled here:

* "(-)" cost rows are positive on Mynet and negative at İş Yatırım: the mapping carries a sign.
* İş Yatırım's ``FAALİYET KARI (ZARARI)`` leaves the equity-method share out; Mynet's
  ``ESAS FAALİYET KARI/ZARARI`` includes it. The primary figure is derived (see ``convert_rows``).
* Mynet's full-year (December) income statement was found scaled by a constant factor against its
  own balance sheet. An income column is therefore kept only when its parent net profit equals the
  balance sheet's net profit for the same period (``check_net_income``).

Banks use another page layout and another consolidation basis; they are refused (``is_bank_layout``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from bs4 import BeautifulSoup

SOURCE = "mynet"
QUARTER_MONTHS = (3, 6, 9, 12)
MAX_PERIODS = 8

_OPTION_URL = re.compile(r"/(\d{4})-(\d{1,2})/([01])/?$")


@dataclass(frozen=True)
class PeriodOption:
    year: int
    month: int
    consolidated: bool
    url: str


# ---------------------------------------------------------------- parsing

def parse_tr_number(text: str) -> Optional[float]:
    """``1.234.567,00`` / ``-4,5`` / ``56374000000`` -> float; None when it is not a number."""
    s = (text or "").replace("TL", "").strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def parse_period_options(html: bytes | str) -> List[PeriodOption]:
    """The period drop-down (``select#i``) of a balance sheet / income statement page.

    Each option's value is the page's own URL, ending ``/<year>-<month>/<c>/`` where ``c`` is 1 for the
    consolidated statement and 0 for the stand-alone one.
    """
    soup = BeautifulSoup(html, "lxml")
    select = soup.find("select", {"id": "i"})
    if not select:
        return []
    out: List[PeriodOption] = []
    for opt in select.find_all("option"):
        value = (opt.get("value") or "").strip()
        m = _OPTION_URL.search(value)
        if not m:
            continue
        url = value if value.startswith("http") else "https://finans.mynet.com" + value
        out.append(PeriodOption(int(m.group(1)), int(m.group(2)), m.group(3) == "1", url))
    return out


def select_periods(options: List[PeriodOption], period_type: str, last_n: Optional[int]) -> List[PeriodOption]:
    """The newest ``last_n`` (at most 8) distinct periods, one page per period.

    A period listed both consolidated and stand-alone is read consolidated. Annual asks for the
    December statements only; quarterly takes every quarter end.
    """
    quarterly = (period_type or "").lower().startswith("q")
    n = max(1, min(int(last_n or 5), MAX_PERIODS))
    best: Dict[Tuple[int, int], PeriodOption] = {}
    for o in options:
        if o.month not in QUARTER_MONTHS or (not quarterly and o.month != 12):
            continue
        key = (o.year, o.month)
        if key not in best or (o.consolidated and not best[key].consolidated):
            best[key] = o
    return [best[k] for k in sorted(best, reverse=True)[:n]]


def parse_rows(html: bytes | str) -> Optional[List[Tuple[str, float]]]:
    """``(label, value)`` for every numeric row of a statement page, in page order; None when the page
    has no statement content (Mynet answers an unknown period with its stock list page)."""
    soup = BeautifulSoup(html, "lxml")
    box = soup.select_one("div.flex-list-1-col")
    if box is None:
        return None
    rows: List[Tuple[str, float]] = []
    for li in box.select("ul > li"):
        key, val = li.find("strong"), li.find("span", class_="text-r")
        if not key or not val:
            continue
        number = parse_tr_number(val.get_text(strip=True))
        if number is not None:
            rows.append((key.get_text(strip=True), number))
    return rows or None


def period_label(year: int, month: int, quarterly: bool) -> str:
    """The primary source's column label: ``2026Q3`` (quarterly) or ``2025`` (annual)."""
    return f"{year}Q{month // 3}" if quarterly else str(year)


# ---------------------------------------------------------------- row names

# Mynet label -> İş Yatırım label (as borsapy writes it, indentation included). Every pair was checked
# against the primary source's own figures for KCHOL, MGROS and TRALT (see the report); a Mynet row not
# listed keeps its own name. Totals that carry the same words on both sides are listed too, so that the
# table of a company is complete under one naming.
BALANCE_MAP: Dict[str, str] = {
    "TOPLAM VARLIKLAR": "TOPLAM VARLIKLAR",
    "TOPLAM KAYNAKLAR": "TOPLAM KAYNAKLAR",
    "DÖNEN VARLIKLAR": "Dönen Varlıklar",
    "DURAN VARLIKLAR": "Duran Varlıklar",
    "KISA VADELİ YÜKÜMLÜLÜKLER": "Kısa Vadeli Yükümlülükler",
    "UZUN VADELİ YÜKÜMLÜLÜKLER": "Uzun Vadeli Yükümlülükler",
    "Ö Z K A Y N A K L A R": "Özkaynaklar",
    "ANA ORTAKLIĞA AİT ÖZKAYNAKLAR": "  Ana Ortaklığa Ait Özkaynaklar",
    "KONTROL GÜCÜ OLMAYAN PAYLAR": "  Azınlık Payları",
    "Nakit ve Nakit Benzerleri": "  Nakit ve Nakit Benzerleri",
    # borsapy's single "Finansal Borçlar" row equals Mynet's long-term borrowings in every period
    # checked (the short-term part is not in the primary table); the same figure is kept so the
    # numbers do not change with the source.
    "Uzun Vadeli Borçlanmalar": "  Finansal Borçlar",
    "Net Dönem Karı/Zararı": "  Dönem Net Kar/Zararı",
    "Geçmiş Yıllar Karları/Zararları": "  Geçmiş Yıllar Kar/Zararları",
    "Ödenmiş Sermaye": "  Ödenmiş Sermaye",
    "Kardan Ayrılan Kısıtlanmış Yedekler": "  Kardan Ayrılan Kısıtlanmış Yedekler",
    "Paylara İlişkin Primler/İskontolar": "  Hisse Senedi İhraç Primleri",
    "Kısa Vadeli Karşılıklar": "  Borç Karşılıkları",
    "Uzun Vadeli Karşılıklar": "    Uzun vadeli karşılıklar",
    "Maddi Duran Varlıklar": "  Maddi Duran Varlıklar",
    "- Diğer Maddi Olmayan Duran Varlıklar": "  Maddi Olmayan Duran Varlıklar",
    "- Şerefiye": "  Şerefiye",
    "Yatırım Amaçlı Gayrimenkuller": "  Yatırım Amaçlı Gayrimenkuller",
    "Özkaynak Yöntemiyle Değerlenen Yatırımlar": "  Özkaynak Yöntemiyle Değerlenen Yatırımlar",
    "Ertelenmiş Vergi Varlığı": "  Ertelenmiş Vergi Varlığı",
    "Ertelenmiş Vergi Yükümlülüğü": "  Ertelenmiş Vergi Yükümlülüğü",
    "Dönem Karı Vergi Yükümlülüğü": "  Dönem Karı Vergi Yükümlülüğü",
    "Satış Amaçlı Sınıflandırılan Duran Varlıklar": "  Satış Amacıyla Elde Tutulan Duran Varlıklar",
    "Satış Amaçlı Sınıflandırılan Varlık Gruplarına İlişkin Yükümlülükler":
        "  Satış Amaçlı Elde Tutulan Duran Varlıklara İlişkin Yükümlülükler",
}

# Mynet label -> (İş Yatırım label, sign). Mynet prints "(-)" cost rows as positive numbers.
INCOME_MAP: Dict[str, Tuple[str, int]] = {
    "Hasılat": ("Satış Gelirleri", 1),
    "Satışların Maliyeti (-)": ("Satışların Maliyeti (-)", -1),
    "Ticari Faaliyetlerden Brüt Kar (Zarar)": ("Ticari Faaliyetlerden Brüt Kar (Zarar)", 1),
    "Finans Sektörü Faaliyetleri Hasılatı": ("Faiz, Ücret, Prim, Komisyon ve Diğer Gelirler", 1),
    "Finans Sektörü Faaliyetleri Maliyeti (-)": ("Faiz, Ücret, Prim, Komisyon ve Diğer Giderler (-)", -1),
    "Finans Sektörü Faaliyetlerinden Brüt Kar (Zarar)": ("Finans Sektörü Faaliyetlerinden Brüt Kar (Zarar)", 1),
    "BRÜT KAR/ZARAR": ("BRÜT KAR (ZARAR)", 1),
    "Genel Yönetim Giderleri (-)": ("Genel Yönetim Giderleri (-)", -1),
    "Pazarlama Giderleri (-)": ("Pazarlama, Satış ve Dağıtım Giderleri (-)", -1),
    "Araştırma ve Geliştirme Giderleri (-)": ("Araştırma ve Geliştirme Giderleri (-)", -1),
    "Esas Faaliyetlerden Diğer Gelirler": ("Diğer Faaliyet Gelirleri", 1),
    "Esas Faaliyetlerden Diğer Giderler (-)": ("Diğer Faaliyet Giderleri (-)", -1),
    "Özkaynak Yöntemiyle Değerlenen Yatırımların Karlarından/Zararlarından Paylar":
        ("Özkaynak Yöntemiyle Değerlenen Yatırımların Kar/Zararlarındaki Paylar", 1),
    "Yatırım Faaliyetlerinden Gelirler": ("  Yatırım Faaliyetlerinden Gelirler", 1),
    "Yatırım Faaliyetlerinden Giderler (-)": ("  Yatırım Faaliyetlerinden Giderler (-)", -1),
    "FİNANSMAN GİDERİ ÖNCESİ FAALİYET KARI/ZARARI": ("Finansman Gideri Öncesi Faaliyet Karı/Zararı", 1),
    "Finansman Gelirleri": ("(Esas Faaliyet Dışı) Finansal Gelirler", 1),
    "Finansman gelirleri": ("(Esas Faaliyet Dışı) Finansal Gelirler", 1),
    "SÜRDÜRÜLEN FAALİYETLER VERGİ ÖNCESİ KARI/ZARARI": ("SÜRDÜRÜLEN FAALİYETLER VERGİ ÖNCESİ KARI (ZARARI)", 1),
    "Sürdürülen Faaliyetler Vergi Gideri/Geliri": ("Sürdürülen Faaliyetler Vergi Geliri (Gideri)", -1),
    "- Dönem Vergi Gideri (-)/Geliri": ("  Dönem Vergi Geliri (Gideri)", -1),
    "- Ertelenmiş Vergi Gideri (-)/Geliri": ("  Ertelenmiş Vergi Geliri (Gideri)", -1),
    "SÜRDÜRÜLEN FAALİYETLER DÖNEM KARI/ZARARI": ("SÜRDÜRÜLEN FAALİYETLER DÖNEM KARI/ZARARI", 1),
    "DÖNEM KARI/ZARARI": ("DÖNEM KARI (ZARARI)", 1),
    "- Kontrol Gücü Olmayan Paylar": ("Azınlık Payları", 1),
    "- Ana Ortaklık Payları": ("Ana Ortaklık Payları", 1),
}

# İş Yatırım's "FAALİYET KARI (ZARARI)" = Mynet's ESAS FAALİYET KARI/ZARARI minus the equity-method share
# when Mynet lists that share above it (KCHOL: 199,249 - 13,324 = 185,925 for 2026Q3; the other two
# companies have no such share and the two figures are equal).
OPERATING_PROFIT_MYNET = "ESAS FAALİYET KARI/ZARARI"
OPERATING_PROFIT_PRIMARY = "FAALİYET KARI (ZARARI)"
EQUITY_SHARE_MYNET = "Özkaynak Yöntemiyle Değerlenen Yatırımların Karlarından/Zararlarından Paylar"

NET_INCOME_PARENT = "Ana Ortaklık Payları"
NET_INCOME_TOTAL = "DÖNEM KARI (ZARARI)"
BALANCE_NET_INCOME_NAMES = ("Dönem Net Kar/Zararı", "Net Dönem Karı/Zararı")


def is_bank_layout(rows: List[Tuple[str, float]], kind: str) -> bool:
    """Banks print another statement (AKTİF TOPLAMI / NET FAİZ GELİRİ ...) on a basis that did not match
    İş Yatırım's (stand-alone there, consolidated here). Refused rather than mapped by guesswork."""
    labels = {label for label, _ in rows}
    if kind == "balance":
        return "AKTİF TOPLAMI" in labels or "TOPLAM VARLIKLAR" not in labels
    return "NET FAİZ GELİRİ/GİDERİ" in labels or "NET DÖNEM KARI/ZARARI" in labels


def convert_rows(rows: List[Tuple[str, float]], kind: str) -> Dict[str, float]:
    """One period's Mynet rows as ``{İş Yatırım row name: value in TRY}``.

    The first occurrence of a Mynet label takes the mapped name; a repeated label (Mynet reuses
    "Diğer Borçlar", "DÖNEM KARI/ZARARI", ... in several sections) and any label without a mapping
    keep Mynet's own name, with " (2)", " (3)" for repeats. No value is altered except the sign
    of the "(-)" income rows and the derived operating profit.
    """
    out: Dict[str, float] = {}
    seen: Dict[str, int] = {}
    equity_share_before_operating = None
    for label, value in rows:
        seen[label] = seen.get(label, 0) + 1
        first = seen[label] == 1
        if kind == "balance":
            name, sign = BALANCE_MAP.get(label), 1
        else:
            name, sign = INCOME_MAP.get(label, (None, 1))
            if label == EQUITY_SHARE_MYNET and first and OPERATING_PROFIT_MYNET not in seen:
                equity_share_before_operating = value
        if not (first and name):
            sign = 1
            name = label if first else f"{label} ({seen[label]})"
        if name in out:
            name = f"{name} (Mynet)"
        out[name] = value * sign
    if kind == "income" and OPERATING_PROFIT_MYNET in seen:
        operating = next(v for l, v in rows if l == OPERATING_PROFIT_MYNET)
        out[OPERATING_PROFIT_PRIMARY] = operating - (equity_share_before_operating or 0.0)
    return out


def build_table(columns: Dict[str, Dict[str, float]]) -> List[Dict[str, object]]:
    """``{period label: {row: value}}`` -> ``[{"Kalem": row, <period>: value, ...}]``, rows in first-seen order."""
    names: List[str] = []
    seen = set()
    for col in columns.values():
        for name in col:
            if name not in seen:
                seen.add(name)
                names.append(name)
    table = []
    for name in names:
        row: Dict[str, object] = {"Kalem": name}
        for label, col in columns.items():
            if name in col:
                row[label] = col[name]
        table.append(row)
    return table


# ---------------------------------------------------------------- cross-check

def reference_net_income(table: List[Dict[str, object]]) -> Dict[str, float]:
    """The balance sheet's net profit per period column, from a statement table of any source."""
    for row in table or []:
        if str(row.get("Kalem", "")).strip() in BALANCE_NET_INCOME_NAMES:
            out = {}
            for k, v in row.items():
                if k != "Kalem":
                    try:
                        out[str(k)] = float(v)
                    except (TypeError, ValueError):
                        pass
            return out
    return {}


def _needs_tie(label: str, newest_year: int) -> bool:
    """Which income columns are held to the balance sheet's net profit: the newest year's, and every full year
    (``2025Q4`` / ``2025``). An earlier year's quarter is a comparative restated in later reports (TMS 29) while the
    balance sheet keeps the figure as first published, so İş Yatırım's own two tables differ there too; Mynet's
    income statement equalled İş Yatırım's for such quarters in the sample, and the column is kept with a note."""
    return label.endswith("Q4") or "Q" not in label or int(label[:4]) == newest_year


def check_net_income(columns: Dict[str, Dict[str, float]], reference: Dict[str, float],
                     tolerance: float = 0.005) -> Tuple[Dict[str, Dict[str, float]], List[str]]:
    """Keep the income columns whose parent net profit equals the balance sheet's (within 0.5 %).

    Returns ``(kept columns, warnings)``. A column held to the check (see ``_needs_tie``) with nothing to
    compare against is dropped too: an unverifiable figure is not passed off as a primary one.
    """
    kept: Dict[str, Dict[str, float]] = {}
    warnings: List[str] = []
    newest_year = max((int(label[:4]) for label in columns), default=0)
    for label, col in columns.items():
        profit = col.get(NET_INCOME_PARENT, col.get(NET_INCOME_TOTAL))
        ref = reference.get(label)
        if not _needs_tie(label, newest_year):
            if profit is None:
                warnings.append(f"mynet gelir tablosu {label} dönemi atlandı: net kâr satırı yok")
            else:
                kept[label] = col
                warnings.append(f"mynet gelir tablosu {label}: önceki yılın çeyreği, bilanço net kârıyla doğrulanamaz "
                                "(sonradan düzeltilmiş karşılaştırma); olduğu gibi alındı")
        elif profit is None or ref is None:
            warnings.append(f"mynet gelir tablosu {label} dönemi atlandı: bilanço net kârıyla karşılaştırılamadı")
        elif abs(profit - ref) > tolerance * max(abs(profit), abs(ref), 1.0):
            warnings.append(f"mynet gelir tablosu {label} dönemi atlandı: net kâr bilançodakiyle tutmuyor "
                            f"({profit:,.0f} ≠ {ref:,.0f})")
        else:
            kept[label] = col
    return kept, warnings
