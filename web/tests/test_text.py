from datetime import date, datetime, timezone

from app import textutil as t


def test_fold_handles_turkish_i_cases_without_locale_traps():
    assert t.fold("İŞ BANKASI") == "is bankasi"
    assert t.fold("ISPARTA") == "isparta"           # 'I' -> 'i' (Türkçede 'ı' olurdu)
    assert t.fold("ışık") == "isik"
    assert t.fold("ÇAĞRI Öğüt ŞÜKRÜ") == "cagri ogut sukru"
    assert t.fold("Koç Holding") == t.fold("KOC HOLDING") == "koc holding"


def test_number_and_date_formats():
    assert t.tr_number(1234.5) == "1.234,50"
    assert t.tr_number(None) == "–"
    assert t.tr_int(1234567) == "1.234.567"
    assert t.tr_pct(0.1234) == "+12,3 %" and t.tr_pct(-0.05) == "-5,0 %" and t.tr_pct(None) == "–"
    assert t.tr_date("2026-12-09") == "09.12.2026" and t.tr_date(date(2026, 1, 5)) == "05.01.2026"
    # Europe/Istanbul = UTC+3 (UTC 21:30 -> ertesi gün 00:30)
    assert t.tr_datetime(datetime(2026, 12, 9, 21, 30, tzinfo=timezone.utc)) == "10.12.2026 00:30"
    assert t.tr_datetime("2026-12-09T10:57:51+00:00") == "09.12.2026 13:57"
    assert t.tr_duration(125) == "2 dk 05 sn" and t.tr_duration(40) == "40 sn"
