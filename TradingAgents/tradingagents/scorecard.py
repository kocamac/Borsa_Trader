"""The scorecard: a run's reports scored dimension by dimension on a fixed ruler.

Division of labour (the point of this module):

* The MODEL reads the finished reports once and gives each dimension a score on the ruler -2..+2 with a
  one-sentence reason and one to three pieces of evidence. It never writes a total.
* THIS MODULE (plain code, tested) turns that into the weighted total on a 0-100 scale, the band, the
  data-confidence level, the agreement of the dimensions, the check that the evidence numbers occur in
  the reports, and the notes for the "Kontrol edilecekler" box.

The scorecard summarises the reports; it is neither a return forecast nor advice, and it says so.
Any change to the ruler, the weights or the rules below raises ``SCORECARD_VERSION``: scores of different
versions are never compared or grouped together.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

SCORECARD_VERSION = 1
SCORECARD_FILE = "scorecard.json"
DISCLAIMER = "Bu puan raporların özetidir, getiri tahmini ya da yatırım tavsiyesi değildir."
INSUFFICIENT = "Veri yetersiz: bu puana dayanarak değerlendirme yapma."

# What the repeatability measurement found (docs/skor/RAPOR_SKOR.md): the total's observed spread across
# repeated scoring of the same reports, shown next to the score as "±N". None until it has been measured.
SCORE_UNCERTAINTY: int | None = 2

BANDS = (            # (lowest total of the band, name); names are neutral on purpose
    (71, "Belirgin olumlu"),
    (56, "Olumlu"),
    (45, "Nötr"),
    (30, "Olumsuz"),
    (0, "Belirgin olumsuz"),
)
RULER = ("+2", "+1", "0", "-1", "-2")
CONFIDENCE_LEVELS = ("Yüksek", "Orta", "Düşük")

# ---------------------------------------------------------------------------------------------------
# The ruler: each dimension's weight and what each of the five steps means. The text goes to the model.
# ---------------------------------------------------------------------------------------------------

PROFILES = ("genel", "banka_sigorta", "holding")


def _anchors(p2, p1, z, m1, m2) -> dict[int, str]:
    return {2: p2, 1: p1, 0: z, -1: m1, -2: m2}


DIMENSIONS: dict[str, dict] = {
    "degerleme": {
        "title": "Değerleme", "weight": 20, "source": "Temel analist",
        "what": "Çarpanların (F/K, PD/DD, FD/Satış vb.) şirketin kendi kârlılığı ve büyümesine göre düzeyi.",
        "anchors": {
            "genel": _anchors(
                "Çarpanlar (F/K, PD/DD, FD/FAVÖK) şirketin kârlılığına ve büyümesine göre belirgin düşük; raporda sektör ya da geçmiş ortalamasına kıyasla belirgin iskonto var.",
                "Çarpanlar kârlılık ve büyümeye göre makul-düşük; iskonto var ama belirgin değil.",
                "Çarpanlar kârlılık ve büyümeyle uyumlu ya da işaretler karışık; ne ucuz ne pahalı.",
                "Çarpanlar kârlılık ve büyümeye göre yüksek; primli fiyatlanıyor.",
                "Çarpanlar kârlılık ve büyümeye göre belirgin yüksek ya da kâr olmadığı için çarpan anlamsız ve fiyat yüksek."),
            "banka_sigorta": _anchors(
                "PD/DD özkaynak getirisine (ROE) göre belirgin düşük ve F/K düşük; sektör ortalamasının belirgin altında.",
                "PD/DD ve F/K özkaynak getirisine göre makul-düşük.",
                "PD/DD ve F/K özkaynak getirisiyle uyumlu ya da işaretler karışık.",
                "PD/DD ve F/K özkaynak getirisine göre yüksek.",
                "PD/DD ve F/K özkaynak getirisine göre belirgin yüksek."),
            "holding": _anchors(
                "Net aktif değer (NAV) iskontosu raporda hesaplanmış ve belirgin derin; F/K ve PD/DD de düşük.",
                "NAV iskontosu var ya da çarpanlar düşük; iskonto belirgin derin değil.",
                "NAV iskontosu veride yok ya da çarpanlar makul; ne ucuz ne pahalı.",
                "Çarpanlar yüksek ya da NAV iskontosu geçmişine göre daralmış.",
                "Çarpanlar belirgin yüksek ya da NAV primi var."),
        },
    },
    "finansal_saglik": {
        "title": "Finansal sağlık", "weight": 20, "source": "Temel analist",
        "what": "Bilanço gücü, borçluluk, nakit üretimi; banka/holdingde sektöre uygun ölçüler.",
        "anchors": {
            "genel": _anchors(
                "Net borç düşük ya da net nakit var, faiz karşılama yüksek, işletme nakit akışı güçlü ve kâra dönüşüyor.",
                "Borçluluk yönetilebilir, nakit akışı pozitif ve yeterli.",
                "Güçlü ve zayıf işaretler dengede; borçluluk orta, nakit akışı dalgalı.",
                "Borçluluk yüksek ya da nakit akışı kârın belirgin altında; faiz yükü baskılıyor.",
                "Aşırı borçluluk, negatif işletme nakit akışı ya da faiz karşılamada yetersizlik."),
            "banka_sigorta": _anchors(
                "Sermaye yeterliliği/özkaynak-aktif oranı güçlü, takipteki alacak oranı düşük ve düşüyor, karşılıklar yeterli, net faiz marjı sağlam.",
                "Sermaye yeterli, takipteki alacak ve karşılık eğilimi kontrol altında; net faiz marjı korunuyor.",
                "Sermaye yeterli ama takipteki alacak ya da net faiz marjı eğilimi karışık; ya da veriler eksik.",
                "Takipteki alacaklar ya da karşılık gideri artıyor, net faiz marjı daralıyor; sermaye tamponu inceliyor.",
                "Sermaye yetersizliği riski, hızla bozulan varlık kalitesi ya da ciddi marj çöküşü."),
            "holding": _anchors(
                "Konsolide bilançoda ana ortaklığa ait özkaynak güçlü; holding düzeyinde net borç düşük, iştiraklerden temettü/nakit akışı güçlü ve sürdürülebilir.",
                "Holding düzeyi borçluluk yönetilebilir, iştirak temettüleri nakit ihtiyacını karşılıyor.",
                "Holding düzeyi veri yok ya da karışık; konsolide rakamlar finans kolu yüzünden okunamıyor.",
                "Holding borcu yüksek ya da iştirak nakit akışı zayıflıyor.",
                "Holding düzeyinde ciddi borç/likidite baskısı."),
        },
    },
    "karlilik_buyume": {
        "title": "Kârlılık ve büyüme eğilimi", "weight": 15, "source": "Temel analist (hesaplanmış özet)",
        "what": "Aynı dönem kıyası, marj eğilimi, reel (enflasyon üstü) büyüme.",
        "anchors": {"genel": _anchors(
            "Aynı dönem kıyasında hasılat ve net kâr enflasyonun belirgin üzerinde (reel) büyüyor, marjlar genişliyor.",
            "Aynı dönem kıyasında kâr ve hasılat enflasyonun üzerinde artıyor; marjlar stabil ya da hafif iyileşiyor.",
            "Büyüme enflasyon civarında ya da kalemler karışık (hasılat artıyor, kâr düşüyor gibi).",
            "Reel olarak küçülme ya da marjlar belirgin daralıyor.",
            "Hasılat ve kâr aynı dönem kıyasında belirgin düşüyor, zarara geçiş ya da marj çöküşü.")},
    },
    "teknik": {
        "title": "Teknik görünüm", "weight": 15, "source": "Teknik analist",
        "what": "Trend, momentum, hacim teyidi.",
        "anchors": {"genel": _anchors(
            "Fiyat 50 ve 200 günlük ortalamanın üstünde, ikisi de yükseliyor, momentum pozitif ve hacimle teyitli.",
            "Fiyat orta vadeli ortalamaların üstünde, momentum pozitif; hacim teyidi zayıf ya da yok.",
            "Yatay ya da karışık: fiyat ortalamalar arasında, momentum nötr.",
            "Fiyat orta vadeli ortalamaların altında ya da momentum negatif.",
            "Fiyat 50 ve 200 günlük ortalamanın altında, ikisi de düşüyor, momentum negatif ve satış hacimle teyitli.")},
    },
    "haber_katalizor": {
        "title": "Haber ve katalizör", "weight": 10, "source": "Haber analisti",
        "what": "Şirkete özel gelişmelerin yönü ve önemi (içeriği okunmuş bildirimler).",
        "anchors": {"genel": _anchors(
            "İçeriği okunmuş, şirkete özel ve maddi olarak olumlu gelişme(ler) var (ör. değerli satın alma/satış, güçlü kâr, temettü artışı).",
            "Şirkete özel olumlu ama sınırlı etkili gelişme(ler).",
            "Rutin bildirimler, yön belirtmeyen ya da içeriği okunamamış haber akışı; materyal gelişme yok.",
            "Şirkete özel olumsuz ama sınırlı etkili gelişme(ler).",
            "İçeriği okunmuş, şirkete özel ve maddi olarak olumsuz gelişme(ler) (ör. soruşturma, zarar, ağır yaptırım).")},
    },
    "makro_sektor": {
        "title": "Makro ve sektör", "weight": 10, "source": "Haber/makro analisti",
        "what": "Faiz, enflasyon, kur ve sektör koşullarının şirkete etkisi.",
        "anchors": {"genel": _anchors(
            "Faiz, enflasyon ve kur ile sektör koşulları şirketin faaliyetine belirgin destekleyici (veriyle gösterilmiş).",
            "Makro ve sektör koşulları genel olarak destekleyici.",
            "Karışık ya da nötr makro/sektör tablosu; ya da makro veri kısmen eksik.",
            "Makro ve sektör koşulları genel olarak baskılayıcı.",
            "Faiz, enflasyon, kur ya da sektör koşulları şirketin faaliyetini belirgin biçimde baskılıyor.")},
    },
    "risk_dengesi": {
        "title": "Risk dengesi", "weight": 10, "source": "Risk ekibi, ayı araştırmacı",
        "what": "Aşağı yönlü risklerin ağırlığı ve belirsizlik (yüksek risk = düşük puan).",
        "anchors": {"genel": _anchors(
            "Aşağı yönlü riskler sınırlı ve tanımlı; risk ekibi tezi ciddi bir itirazla karşılamıyor, belirsizlik düşük.",
            "Riskler var ama yönetilebilir; risk ekibinin çoğunluğu rahat.",
            "Riskler ve fırsatlar dengede; risk ekibi bölünmüş.",
            "Belirgin aşağı yönlü riskler ve yüksek belirsizlik; ayı tezi güçlü.",
            "Ağır, olası ve yakın aşağı yönlü riskler; risk ekibi ve ayı araştırmacı belirgin biçimde uyarıyor.")},
    },
}
KEYS = tuple(DIMENSIONS)
assert sum(d["weight"] for d in DIMENSIONS.values()) == 100


def anchors_for(key: str, profile: str) -> dict[int, str]:
    table = DIMENSIONS[key]["anchors"]
    return table.get(profile) or table["genel"]


def ruler_text(profile: str) -> str:
    """The ruler as the prompt shows it: per dimension its weight, meaning and the five steps."""
    out = []
    for key, d in DIMENSIONS.items():
        out.append(f"### {key} — {d['title']} (ağırlık {d['weight']}; kaynak: {d['source']})\n{d['what']}")
        for step in (2, 1, 0, -1, -2):
            out.append(f"  {step:+d}: {anchors_for(key, profile)[step]}".replace("+0", "0"))
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------------
# What the model returns
# ---------------------------------------------------------------------------------------------------

class Evidence(BaseModel):
    text: str = Field(description="Tek kısa dayanak; rakam içeriyorsa rakam raporlardaki gibi yazılır.")
    source: str = Field(description="Dayanağın geçtiği rapor/veri: 'temel analist', 'teknik analist', 'haber analisti', 'araştırma yöneticisi', 'risk ekibi', 'portföy yöneticisi' ya da veri kapsamı.")


class DimensionScore(BaseModel):
    key: Literal[tuple(KEYS)]  # type: ignore[valid-type]
    assessable: bool = Field(description="false: raporlarda bu boyutu puanlamaya yetecek dayanak yok.")
    score: int | None = Field(default=None, ge=-2, le=2, description="Cetvel basamağı -2..+2; değerlendirilemiyorsa boş.")
    rationale: str = Field(description="Tek cümlelik gerekçe (ya da değerlendirilemeyişin nedeni).")
    evidence: list[Evidence] = Field(default_factory=list, description="1-3 dayanak; dayanağı olmayan boyut puanlanmaz.")


class ScorecardOutput(BaseModel):
    dimensions: list[DimensionScore] = Field(description="Yedi boyutun her biri için bir kayıt.")
    bull_strength: int = Field(ge=1, le=5, description="Boğa tezinin gücü (1 zayıf, 5 güçlü), raporlardaki kanıta göre.")
    bear_strength: int = Field(ge=1, le=5, description="Ayı tezinin gücü (1 zayıf, 5 güçlü), raporlardaki kanıta göre.")
    watch_items: list[str] = Field(default_factory=list, description="Puanı değiştirebilecek gelişmeler (en fazla 4); portföy yöneticisinin tetikleyicilerinden.")


# ---------------------------------------------------------------------------------------------------
# Profile of the company
# ---------------------------------------------------------------------------------------------------

_BANK = ("banka", "bank", "sigorta", "insurance", "emeklilik")
_HOLDING = ("holding", "holdinq")
_FINANCIAL_SECTOR = ("mali kuruluş", "financial")


def _fold(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "ı").lower().replace("i̇", "i")


def detect_profile(final_state: dict) -> str:
    """``banka_sigorta`` / ``holding`` / ``genel`` from the company name and sector the reports state.

    Only the name lines (``Name:``, the first heading) and the sector lines are read: a word such as
    "bankacılık" elsewhere in a holding's report must not make it a bank.
    """
    text = "\n".join(str(final_state.get(k) or "") for k in ("fundamentals_report", "market_report"))
    names = re.findall(r"(?im)^(?:name|şirket|company)\s*:\s*(.+)$", text)
    first_heading = re.findall(r"(?m)^#\s+(.+)$", str(final_state.get("fundamentals_report") or ""))[:1]
    name = _fold(" ".join(names + first_heading))
    sector = _fold(" ".join(re.findall(r"(?im)^(?:sector|sektör)\s*:\s*(.+)$", text)))
    if any(k in name for k in _HOLDING):
        return "holding"
    if any(k in name for k in _BANK):
        return "banka_sigorta"
    if any(k in sector for k in _HOLDING):
        return "holding"
    if any(k in sector for k in _BANK) or any(k in sector for k in _FINANCIAL_SECTOR):
        return "banka_sigorta"
    return "genel"


# ---------------------------------------------------------------------------------------------------
# Evidence check
# ---------------------------------------------------------------------------------------------------

_NUMBER = re.compile(r"(?<![\w.])[-+]?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|(?<![\w.])[-+]?\d+(?:[.,]\d+)?")


def _to_float(token: str) -> tuple[float, int] | None:
    """A number as written in a Turkish or English text -> (value, decimals); None if it is not one."""
    t = token.strip().lstrip("+")
    sign = -1.0 if t.startswith("-") else 1.0
    t = t.lstrip("-")
    if not t:
        return None
    last_dot, last_comma = t.rfind("."), t.rfind(",")
    if last_dot >= 0 and last_comma >= 0:                       # both: the later one is the decimal mark
        dec = "." if last_dot > last_comma else ","
        thou = "," if dec == "." else "."
        t = t.replace(thou, "")
        t = t.replace(dec, ".")
    elif last_dot >= 0 or last_comma >= 0:
        mark = "." if last_dot >= 0 else ","
        parts = t.split(mark)
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3 and parts[0] != "0"):
            t = "".join(parts)                                   # 1.234 / 1,234,567: thousands
        else:
            t = t.replace(mark, ".")
    try:
        value = float(t)
    except ValueError:
        return None
    decimals = len(t.split(".")[1]) if "." in t else 0
    return sign * value, decimals


def _numbers(text: str) -> list[tuple[float, int]]:
    out = []
    for m in _NUMBER.finditer(text or ""):
        parsed = _to_float(m.group(0))
        if parsed:
            out.append(parsed)
    return out


def _significant(value: float, decimals: int) -> bool:
    """Single digits and plain years are incidental in a sentence ("3 etken", "2026"): not worth checking."""
    return not (decimals == 0 and (abs(value) < 10 or 1900 <= abs(value) <= 2100))


def evidence_verified(text: str, corpus_numbers: list[tuple[float, int]]) -> bool | None:
    """True when every checkable number of ``text`` occurs in the reports (format-tolerant: 1.234,5 = 1234.5,
    equal at the evidence's own precision); False when one does not; None when the text has none to check."""
    wanted = [n for n in _numbers(text) if _significant(*n)]
    if not wanted:
        return None
    for value, decimals in wanted:
        if not any(round(v, decimals) == round(value, decimals) or abs(v - value) < 1e-9 for v, _ in corpus_numbers):
            return False
    return True


# ---------------------------------------------------------------------------------------------------
# Total, band, agreement, confidence
# ---------------------------------------------------------------------------------------------------

def band_for(total: int) -> str:
    for floor, name in BANDS:
        if total >= floor:
            return name
    return BANDS[-1][1]


def total_from(scores: dict[str, int | None]) -> tuple[int | None, dict[str, float]]:
    """(0-100 total, effective weights) from the scores; a dimension scored ``None`` gives its weight to the rest.

    -2 -> 0, 0 -> 50, +2 -> 100 on the weighted mean; rounded half up. No scored dimension -> (None, {}).
    """
    scored = {k: s for k, s in scores.items() if s is not None and k in DIMENSIONS}
    if not scored:
        return None, {}
    weight_sum = sum(DIMENSIONS[k]["weight"] for k in scored)
    eff = {k: DIMENSIONS[k]["weight"] * 100.0 / weight_sum for k in scored}
    mean = sum(eff[k] * scored[k] for k in scored) / 100.0
    return int((mean + 2) / 4 * 100 + 0.5), eff


def contribution(score: int, effective_weight: float) -> float:
    """Points above (+) or below (-) the neutral 50 that one dimension adds to the total."""
    return round(effective_weight * score / 4.0, 1)


def agreement(scores: dict[str, int | None], bull: int | None, bear: int | None) -> dict:
    """How well the dimensions agree: the spread of the scores, plus the bull/bear strength gap."""
    vals = [s for s in scores.values() if s is not None]
    spread = (max(vals) - min(vals)) if vals else 0
    state = "confirming" if spread <= 2 else ("partial" if spread == 3 else "conflicting")
    label = {"confirming": "Boyutlar birbirini doğruluyor", "partial": "Boyutlar kısmen ayrışıyor",
             "conflicting": "Boyutlar birbiriyle çelişiyor"}[state]
    out = {"state": state, "label": label, "spread": spread, "bull_strength": bull, "bear_strength": bear,
           "thesis_gap": (abs(bull - bear) if bull is not None and bear is not None else None)}
    return out


_PERIOD = re.compile(r"\b(20\d{2})\s*[/-]?\s*Q([1-4])\b|\b(20\d{2})\s*[/-]?\s*(3|6|9|12)\s*A\b", re.IGNORECASE)
_Q_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}


def statement_age_days(fundamentals_text: str, as_of: date) -> int | None:
    """Days between the newest statement period named in the fundamentals report and the analysis date."""
    newest: date | None = None
    for m in _PERIOD.finditer(fundamentals_text or ""):
        if m.group(1):
            year, month_day = int(m.group(1)), _Q_END[int(m.group(2))]
        else:
            year, month_day = int(m.group(3)), (int(m.group(4)), 30 if int(m.group(4)) in (6, 9) else 31)
        end = date(year, *month_day)
        if end <= as_of and (newest is None or end > newest):
            newest = end
    return (as_of - newest).days if newest else None


CORE_ITEMS = ("Fiyat verisi (OHLCV)", "Şirket profili ve oranlar", "Bilanço", "Gelir tablosu", "Nakit akışı")
STATEMENTS = ("Bilanço", "Gelir tablosu", "Nakit akışı")
STALE_DAYS = 200      # a statement older than this (consistent with the vendor's own refusal limit): Düşük
AGING_DAYS = 135      # older than this: at most Orta


def data_confidence(coverage_rows: list[dict] | None, findings: list[str] | None, unassessable: int,
                    statement_age: int | None, unverified_dims: int = 0, bist: bool = True) -> tuple[str, list[str]]:
    """(level, reasons) for how far the data behind the score can be trusted. Code only; each rule is a line.

    Düşük  : two or more core items missing; or three or more dimensions not assessable; or the newest
             statement older than ``STALE_DAYS``.
    Orta   : (otherwise, at most) one core item missing; a statement item from a backup source or from the second
             source (Mynet: "kaynak birincil değil"); the profile/ratios
             item partial or not from Borsa MCP on a BIST symbol; the macro item missing; one or two dimensions
             not assessable; three or more flagged items in "Kontrol edilecekler"; two or more dimensions whose
             evidence numbers are not in the reports; a statement older than ``AGING_DAYS``.
    Yüksek : none of the above.
    """
    rows = {r.get("item"): r for r in (coverage_rows or [])}
    low: list[str] = []
    mid: list[str] = []
    missing = [i for i in CORE_ITEMS if i in rows and str(rows[i].get("status", "")).startswith(("yok", "ulaşılamadı"))]
    if len(missing) >= 2:
        low.append("İki ya da daha fazla çekirdek veri kalemi alınamadı: " + ", ".join(missing))
    elif missing:
        mid.append(f"Çekirdek veri kalemi alınamadı: {missing[0]}")
    for item in STATEMENTS:
        row = rows.get(item)
        if row and item not in missing and ("ikinci kaynak" in str(row.get("status", "")) or "ikinci kaynak" in str(row.get("source", ""))):
            mid.append(f"{item} ikinci kaynaktan (Mynet) geldi; kaynak birincil değil")
        elif row and item not in missing and ("yedek" in str(row.get("status", "")) or "yedeği" in str(row.get("source", ""))):
            mid.append(f"{item} yedek kaynaktan geldi")
    prof = rows.get("Şirket profili ve oranlar")
    if prof and "Şirket profili ve oranlar" not in missing:
        status, source = str(prof.get("status", "")), str(prof.get("source", ""))
        if "kısmen" in status:
            gone = ", ".join(prof.get("missing") or []) or "bir kısmı"
            mid.append(f"Şirket profili ve oranlar kısmen geldi (eksik: {gone})")
        elif bist and not source.startswith("Borsa MCP"):
            mid.append(f"Şirket profili ve oranlar Borsa MCP yerine {source} kaynağından geldi")
        elif "yedek" in status:
            mid.append("Şirket profili ve oranlar yedek kaynaktan geldi")
    macro = rows.get("Makro göstergeler")
    if macro and str(macro.get("status", "")).startswith(("yok", "ulaşılamadı")):
        mid.append("Makro göstergeler alınamadı")
    if unassessable >= 3:
        low.append(f"{unassessable} boyut değerlendirilemedi")
    elif unassessable:
        mid.append(f"{unassessable} boyut değerlendirilemedi")
    if statement_age is not None:
        if statement_age > STALE_DAYS:
            low.append(f"Mali tablo {statement_age} günlük (sınır {STALE_DAYS})")
        elif statement_age > AGING_DAYS:
            mid.append(f"Mali tablo {statement_age} günlük (sınır {AGING_DAYS})")
    if findings and len(findings) >= 3:
        mid.append(f"'Kontrol edilecekler' kutusunda {len(findings)} madde var")
    if unverified_dims >= 2:
        mid.append(f"{unverified_dims} boyutun dayanak rakamı raporlarda bulunamadı")
    if low:
        return "Düşük", low + mid
    if mid:
        return "Orta", mid
    return "Yüksek", []


def decision_conflict(rating: str | None, band: str | None) -> str | None:
    """A "Kontrol edilecekler" line when the portfolio manager's rating and the score's band point opposite ways."""
    r = (rating or "").strip().lower()
    if not band:
        return None
    up = band in ("Olumlu", "Belirgin olumlu")
    down = band in ("Olumsuz", "Belirgin olumsuz")
    if r in ("buy", "overweight") and down or r in ("sell", "underweight") and up:
        return (f"Portföy yöneticisi kararı ({rating}) ile skor kartı bandı ({band}) ters yönde; "
                "kararın dayanağı ile puanın dayanağını karşılaştır.")
    if r == "hold" and band in ("Belirgin olumlu", "Belirgin olumsuz"):
        return f"Karar Hold iken skor kartı bandı {band}; karar ile puan arasındaki farkın nedenini kontrol et."
    return None


# ---------------------------------------------------------------------------------------------------
# Build the card from the model's raw output
# ---------------------------------------------------------------------------------------------------

def _report_corpus(final_state: dict) -> str:
    parts = [str(final_state.get(k) or "") for k in
             ("market_report", "sentiment_report", "news_report", "fundamentals_report", "investment_plan",
              "trader_investment_plan", "final_trade_decision")]
    for state_key in ("investment_debate_state", "risk_debate_state"):
        parts.append(json.dumps(final_state.get(state_key) or {}, ensure_ascii=False))
    return "\n".join(parts)


def _rating(final_state: dict) -> str | None:
    value = final_state.get("final_rating")
    if value:
        return str(value)
    m = re.search(r"(?im)^\*\*Rating\*\*:\s*(\w+)", str(final_state.get("final_trade_decision") or ""))
    return m.group(1) if m else None


def build(final_state: dict, raw: dict | None, *, ticker: str, trade_date: str, findings: list[str] | None = None) -> dict | None:
    """The finished card (a plain dict, JSON-ready) from ``raw`` (``ScorecardOutput.model_dump()``); None without raw."""
    if not raw:
        return None
    profile = detect_profile(final_state)
    corpus_numbers = _numbers(_report_corpus(final_state))
    by_key = {d.get("key"): d for d in raw.get("dimensions") or []}
    dims: list[dict] = []
    scores: dict[str, int | None] = {}
    unverified = 0
    for key, meta in DIMENSIONS.items():
        d = by_key.get(key) or {}
        evidence = []
        for e in (d.get("evidence") or [])[:3]:
            text = str(e.get("text") or "").strip()
            if text:
                evidence.append({"text": text, "source": str(e.get("source") or "").strip(),
                                 "verified": evidence_verified(text, corpus_numbers)})
        score = d.get("score") if d.get("assessable", False) else None
        note = None
        if not d:
            note = "Model bu boyutu döndürmedi; değerlendirilemedi."
            score = None
        elif score is None:
            note = "Değerlendirilemedi: " + (str(d.get("rationale") or "dayanak yok").strip())
        elif not evidence:
            note = "Dayanak yazılmadığı için puanlanmadı (değerlendirilemedi)."
            score = None
        if score is not None and any(e["verified"] is False for e in evidence):
            note = "Dayanağı doğrulanamadı: yazılan rakam raporlarda bulunamadı."
            unverified += 1
        if score is not None:
            score = max(-2, min(2, int(score)))
        scores[key] = score
        dims.append({"key": key, "title": meta["title"], "weight": meta["weight"], "effective_weight": None,
                     "score": score, "assessable": score is not None, "contribution": None,
                     "rationale": str(d.get("rationale") or "").strip(), "evidence": evidence, "note": note})
    total, eff = total_from(scores)
    for row in dims:
        if row["score"] is not None:
            row["effective_weight"] = round(eff[row["key"]], 1)
            row["contribution"] = contribution(row["score"], eff[row["key"]])
    unassessable = sum(1 for r in dims if r["score"] is None)
    age = None
    try:
        age = statement_age_days(str(final_state.get("fundamentals_report") or ""), date.fromisoformat(trade_date))
    except ValueError:
        pass
    level, reasons = data_confidence(final_state.get("data_coverage"), findings, unassessable, age, unverified,
                                     bist=str(ticker).upper().endswith(".IS"))
    band = band_for(total) if total is not None else None
    shown_band = band if (level != "Düşük" and band) else None
    scored = [r for r in dims if r["score"] is not None]
    up = sorted((r for r in scored if r["contribution"] > 0), key=lambda r: -r["contribution"])[:3]
    down = sorted((r for r in scored if r["contribution"] < 0), key=lambda r: r["contribution"])[:3]
    rating = _rating(final_state)
    return {
        "schema": "scorecard", "version": SCORECARD_VERSION,
        "ticker": ticker, "analysis_date": trade_date,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "profile": profile, "rating": rating,
        "total": total, "band": band, "band_shown": shown_band,
        "uncertainty": SCORE_UNCERTAINTY,
        "confidence": level, "confidence_reasons": reasons,
        "statement_age_days": age,
        "agreement": agreement(scores, raw.get("bull_strength"), raw.get("bear_strength")),
        "dimensions": dims,
        "top_up": [r["key"] for r in up], "top_down": [r["key"] for r in down],
        "watch": [str(w).strip() for w in (raw.get("watch_items") or []) if str(w).strip()][:4],
        "conflict_note": decision_conflict(rating, band if level != "Düşük" else None),
        "unverified": [r["key"] for r in dims if (r["note"] or "").startswith("Dayanağı doğrulanamadı")],
        "disclaimer": DISCLAIMER,
    }


def check_lines(card: dict | None) -> list[str]:
    """What the scorecard adds to the "Kontrol edilecekler" box."""
    if not card:
        return []
    out = []
    if card.get("conflict_note"):
        out.append(card["conflict_note"])
    for key in card.get("unverified") or []:
        out.append(f"Skor kartı '{DIMENSIONS[key]['title']}' boyutunun dayanağı doğrulanamadı: yazılan rakam raporlarda bulunamadı.")
    return out


# ---------------------------------------------------------------------------------------------------
# Markdown for the report
# ---------------------------------------------------------------------------------------------------

def _signed(n: int | float) -> str:
    return f"{n:+d}" if isinstance(n, int) else f"{n:+.1f}"


def as_markdown(card: dict | None) -> str:
    """The scorecard section of the report ("" without a card). Words carry the meaning, never colour alone."""
    if not card:
        return ""
    total = card.get("total")
    if total is None:
        return ("## Skor kartı\n\nBu koşuda hiçbir boyut puanlanamadı; skor kartı oluşturulamadı.\n\n"
                f"_{card.get('disclaimer', DISCLAIMER)}_\n\n")
    unc = f" (±{card['uncertainty']})" if card.get("uncertainty") else ""
    band = card["band_shown"] or INSUFFICIENT
    ag = card["agreement"]
    lines = ["## Skor kartı", "",
             f"**Toplam puan: {total}/100{unc}** · Bant: **{band}** · Veri güveni: **{card['confidence']}** · {ag['label']}",
             ""]
    if card["band_shown"] is None:
        lines += [f"> {INSUFFICIENT} (Puan: {total}, hesaplanan bant: {card['band']}.)", ""]
    if card["confidence_reasons"]:
        lines += ["Veri güvenini sınırlayanlar: " + "; ".join(card["confidence_reasons"]) + ".", ""]
    if ag.get("bull_strength") is not None and ag.get("bear_strength") is not None:
        lines += [f"Boğa tezi gücü {ag['bull_strength']}/5, ayı tezi gücü {ag['bear_strength']}/5; boyut puanları arası fark {ag['spread']}.", ""]
    lines += ["| Boyut | Puan (−2…+2) | Ağırlık | Katkı | Gerekçe | Dayanaklar |", "|---|---|---|---|---|---|"]
    for r in card["dimensions"]:
        if r["score"] is None:
            lines.append(f"| {r['title']} | değerlendirilemedi | {r['weight']} → 0 | – | {r['note'] or ''} | – |")
            continue
        ev = "<br>".join(f"{e['text']} ({e['source']})" + (" ⚠ doğrulanamadı" if e["verified"] is False else "") for e in r["evidence"])
        why = r["rationale"] + (f" _{r['note']}_" if r["note"] else "")
        lines.append(f"| {r['title']} | {_signed(r['score'])} | {r['weight']}→{r['effective_weight']:g} | {_signed(r['contribution'])} | {why} | {ev} |")
    titles = {r["key"]: r for r in card["dimensions"]}
    if card["top_up"]:
        lines += ["", "**Puanı en çok yukarı çeken etkenler:** " + "; ".join(
            f"{titles[k]['title']} ({_signed(titles[k]['contribution'])})" for k in card["top_up"])]
    if card["top_down"]:
        lines += ["", "**Puanı en çok aşağı çeken etkenler:** " + "; ".join(
            f"{titles[k]['title']} ({_signed(titles[k]['contribution'])})" for k in card["top_down"])]
    if card["watch"]:
        lines += ["", "**Puanı değiştirecek gelişmeler:**"] + [f"- {w}" for w in card["watch"]]
    lines += ["", f"_{card['disclaimer']} Skor kartı sürümü {card['version']}; farklı sürümlerin puanları karşılaştırılmaz._", "", ""]
    return "\n".join(lines)


def write_json(card: dict | None, directory) -> None:
    """``scorecard.json`` next to the report; no card means no file (an old or scorecard-less run has none)."""
    from pathlib import Path

    target = Path(directory) / SCORECARD_FILE
    if not card or card.get("total") is None:
        target.unlink(missing_ok=True)
        return
    target.write_text(json.dumps(card, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------------------------------
# The model call (one per run)
# ---------------------------------------------------------------------------------------------------

def _clip(text, limit: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " …(kısaltıldı)"


def build_prompt(final_state: dict, coverage_rows: list[dict] | None, notes: list[str] | None, profile: str,
                 language_instruction: str = "") -> str:
    cov = "\n".join(f"- {r.get('item')}: {r.get('source')} — {r.get('status')}"
                    + (f" (eksik: {', '.join(r['missing'])})" if r.get("missing") else "") for r in (coverage_rows or [])) or "(veri kapsamı kaydı yok)"
    risk = final_state.get("risk_debate_state") or {}
    debate = final_state.get("investment_debate_state") or {}
    return f"""Sen bir puanlama düğümüsün. Aşağıda bir analiz koşusunun TAMAMLANMIŞ raporları var. Görevin yeni bilgi üretmek değil, raporlarda yazanı aşağıdaki sabit cetvele oturtmaktır.

KURALLAR
1. Her boyut için cetvelden bir basamak seç (-2, -1, 0, +1, +2) ve tek cümlelik gerekçe yaz. TOPLAM PUAN YAZMA; toplamı kod hesaplar.
2. Her puanlanan boyut için 1-3 dayanak yaz. Dayanak raporlarda AYNEN geçen bir bulguya dayanmalı; rakam yazıyorsan rakamı raporlardaki gibi yaz, kendin hesaplayıp yeni rakam üretme. Dayanağı olmayan boyutu puanlama: assessable=false, score boş, nedenini rationale'a yaz.
3. Raporda olmayan hiçbir bilgiyi (rakam, haber, oran) ekleme. Veride yoksa 'veride yok' de ve o boyutu ya 0'da bırak (karışık/yön belirsiz ise) ya da değerlendirilemedi işaretle.
4. Veri güveni puanı etkilemez; veri eksikse bunu dayanak olarak kullanma, yalnız eldeki kanıta bak. (Güveni kod ayrıca hesaplıyor.)
5. Boğa ve ayı tezlerinin gücünü 1-5 ölç (raporlardaki kanıtın kalitesine göre, hangisini sevdiğine göre değil).
6. watch_items: portföy yöneticisinin kararındaki tetikleyici/izleme maddelerinden en fazla 4 tanesi (puanı değiştirebilecek gelişmeler); yoksa boş bırak.
7. Bu bir getiri tahmini ya da tavsiye DEĞİL; 'al', 'sat', 'kazandırır' gibi ifadeler kullanma.

ŞİRKET PROFİLİ: {profile} (boyut 1 ve 2'nin çapaları buna göre seçildi)

CETVEL (boyut, ağırlık ve her basamağın anlamı)
{ruler_text(profile)}

VERİ KAPSAMI (yalnız bilgi için)
{cov}
{chr(10).join('- ' + n for n in (notes or []))}

=== TEMEL ANALİST ===
{_clip(final_state.get('fundamentals_report'), 12000)}

=== TEKNİK ANALİST ===
{_clip(final_state.get('market_report'), 9000)}

=== HABER/MAKRO ANALİSTİ ===
{_clip(final_state.get('news_report'), 12000)}

=== DUYARLILIK ANALİSTİ ===
{_clip(final_state.get('sentiment_report'), 3000)}

=== BOĞA ARAŞTIRMACI ===
{_clip(debate.get('bull_history'), 5000)}

=== AYI ARAŞTIRMACI ===
{_clip(debate.get('bear_history'), 5000)}

=== ARAŞTIRMA YÖNETİCİSİ ===
{_clip(final_state.get('investment_plan'), 5000)}

=== TRADER ===
{_clip(final_state.get('trader_investment_plan'), 3000)}

=== RİSK EKİBİ (agresif / muhafazakâr / nötr) ===
{_clip(risk.get('aggressive_history'), 3500)}
---
{_clip(risk.get('conservative_history'), 3500)}
---
{_clip(risk.get('neutral_history'), 3500)}

=== PORTFÖY YÖNETİCİSİ KARARI ===
{_clip(final_state.get('final_trade_decision'), 6000)}

Yedi boyutun hepsi için birer kayıt döndür (key: {', '.join(KEYS)}). Yalnızca bu istemdeki kanıtı kullan; dış araç çağırma.
{language_instruction}"""


class _UsageProbe:
    """Counts the tokens of the one scoring call (the run's own stats handler counts it in the totals too)."""

    def __new__(cls):
        from langchain_core.callbacks import BaseCallbackHandler

        class Probe(BaseCallbackHandler):
            def __init__(self):
                super().__init__()
                self.tokens_in = 0
                self.tokens_out = 0
                self.llm_calls = 0

            def on_chat_model_start(self, *a, **k):
                self.llm_calls += 1

            def on_llm_start(self, *a, **k):
                self.llm_calls += 1

            def on_llm_end(self, response, **k):
                try:
                    meta = getattr(response.generations[0][0].message, "usage_metadata", None) or {}
                except (IndexError, AttributeError, TypeError):
                    meta = {}
                self.tokens_in += meta.get("input_tokens", 0)
                self.tokens_out += meta.get("output_tokens", 0)

        return Probe()


def score_with_llm(llm, final_state: dict, coverage_rows: list[dict] | None, notes: list[str] | None) -> tuple[dict | None, dict]:
    """The single scoring call: (raw output as a dict or None when it failed, its token usage)."""
    from tradingagents.agents.context import get_language_instruction
    from tradingagents.agents.structured import bind_structured

    probe = _UsageProbe()
    usage = {"llm_calls": 0, "tokens_in": 0, "tokens_out": 0}
    structured = bind_structured(llm, ScorecardOutput, "Scorecard")
    if structured is None:
        return None, usage
    prompt = build_prompt(final_state, coverage_rows, notes, detect_profile(final_state), get_language_instruction())
    try:
        result = structured.invoke(prompt, config={"callbacks": [probe]})
    except Exception:  # noqa: BLE001  (a failed scoring call must never fail the run it summarises)
        import logging
        logging.getLogger(__name__).warning("Scorecard: the scoring call failed", exc_info=True)
        result = None
    usage = {"llm_calls": probe.llm_calls, "tokens_in": probe.tokens_in, "tokens_out": probe.tokens_out}
    if result is None:
        return None, usage
    return (result.model_dump() if hasattr(result, "model_dump") else dict(result)), usage


def create_scorecard_node(llm):
    """The graph node after the portfolio manager: one scoring call over the finished reports."""

    def scorecard_node(state) -> dict:
        from tradingagents.dataflows import coverage

        raw, usage = score_with_llm(llm, state, coverage.summary(), coverage.notes())
        return {"scorecard_raw": raw or {}, "scorecard_usage": usage}

    return scorecard_node


def attach(final_state: dict, ticker: str, trade_date: str) -> dict | None:
    """Build the card from the node's raw answer and fold its notes into the "Kontrol edilecekler" findings.

    Call after ``data_coverage`` and ``consistency_checks`` are on the state. Sets ``final_state["scorecard"]``
    (None when the run had no scoring call or it failed) and returns it.
    """
    findings = list(final_state.get("consistency_checks") or [])
    card = build(final_state, final_state.get("scorecard_raw"), ticker=ticker, trade_date=trade_date, findings=findings)
    final_state["scorecard"] = card
    if card and final_state.get("consistency_checks") is not None:
        final_state["consistency_checks"] = findings + check_lines(card)
    return card


def usage_block(final_state: dict) -> dict | None:
    """The scorecard part of ``usage.json``: the scoring call's own tokens and what came out."""
    card, usage = final_state.get("scorecard"), final_state.get("scorecard_usage")
    if not usage and not card:
        return None
    return {"version": SCORECARD_VERSION, **(usage or {}),
            "total": (card or {}).get("total"), "band": (card or {}).get("band_shown"),
            "confidence": (card or {}).get("confidence"), "produced": bool(card)}
