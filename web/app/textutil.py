"""Türkçe karakter duyarsız arama, sayı ve tarih biçimi (yerel ayardan bağımsız)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

# Türkiye 2016'dan beri sabit UTC+3 kullanır; zoneinfo/tzdata gerektirmez.
ISTANBUL = timezone(timedelta(hours=3), "Europe/Istanbul")

_FOLD = str.maketrans({
    "İ": "i", "I": "i", "ı": "i", "Ş": "s", "ş": "s", "Ç": "c", "ç": "c", "Ğ": "g", "ğ": "g",
    "Ö": "o", "ö": "o", "Ü": "u", "ü": "u", "Â": "a", "â": "a", "Î": "i", "î": "i", "Û": "u", "û": "u",
})


def fold(text: str) -> str:
    """Küçük harfe ve ASCII'ye indirger: 'İŞ BANKASI' ve 'is bankasi' aynı olur.

    Python'un lower()'ı 'I' -> 'i' ve 'İ' -> 'i̇' yapar; bu yüzden harfler elle eşlenir.
    """
    return (text or "").translate(_FOLD).lower().strip()


def tr_number(value, digits: int = 2) -> str:
    """1234.5 -> 1.234,50"""
    if value is None or value == "":
        return "–"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    s = f"{v:,.{digits}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def tr_pct(value, digits: int = 1, sign: bool = True) -> str:
    if value is None:
        return "–"
    s = tr_number(value * 100, digits)
    if sign and value > 0:
        s = "+" + s
    return s + " %"


def tr_int(value) -> str:
    return tr_number(value, 0)


def to_istanbul(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ISTANBUL)


def tr_date(value) -> str:
    """GG.AA.YYYY"""
    if value in (None, ""):
        return "–"
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    return f"{value.day:02d}.{value.month:02d}.{value.year}"


def tr_datetime(value) -> str:
    """GG.AA.YYYY SS:DD (Europe/Istanbul); ISO metin ya da datetime kabul eder (UTC varsayılır)."""
    if value in (None, ""):
        return "–"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    local = to_istanbul(value)
    return f"{tr_date(local.date())} {local:%H:%M}"


def tr_duration(seconds) -> str:
    if seconds is None:
        return "–"
    s = int(seconds)
    m, s = divmod(s, 60)
    return f"{m} dk {s:02d} sn" if m else f"{s} sn"


def today_istanbul() -> date:
    return datetime.now(timezone.utc).astimezone(ISTANBUL).date()


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
