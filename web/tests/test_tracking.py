from datetime import date

from app import tracking as tr


def series(start, values, step=1):
    from datetime import timedelta

    return [(start + timedelta(days=i * step), v) for i, v in enumerate(values)]


def test_add_months_clamps_to_month_end():
    assert tr.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert tr.add_months(date(2026, 12, 9), 3) == date(2027, 3, 9)
    assert tr.add_months(date(2026, 8, 31), 6) == date(2027, 2, 28)
    assert tr.add_months(date(2026, 3, 15), 12) == date(2027, 3, 15)


def daily(start, end, f):
    from datetime import timedelta

    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append((d, f((d - start).days)))
        d += timedelta(days=1)
    return out


REPORT = {"dir": "KCHOL.IS_20260105_090000", "ticker": "KCHOL.IS", "market": "bist", "rating": "Buy", "analysis_date": "2026-01-05"}


def test_horizons_returns_alpha_and_usd_with_fixed_series():
    today = date(2026, 12, 9)
    stock = daily(date(2025, 12, 20), today, lambda i: 100 + i * 0.1)         # düz artış
    bench = daily(date(2025, 12, 20), today, lambda i: 1000 + i)
    fx = daily(date(2025, 12, 20), today, lambda i: 40 + i * 0.01)
    row = tr.compute_row(REPORT, stock, bench, fx, today)
    e = dict(stock)[date(2026, 1, 5)]
    assert row["entry"] == e and row["state"] == "ok" and row["group"] == "Al"
    h1 = row["horizons"][1]
    d1 = h1["date"]
    assert d1 == "2026-02-05"
    p1 = dict(stock)[date.fromisoformat(d1)]
    assert abs(h1["ret"] - (p1 / e - 1)) < 1e-12
    b0, b1 = dict(bench)[date(2026, 1, 5)], dict(bench)[date(2026, 2, 5)]
    assert abs(h1["bench"] - (b1 / b0 - 1)) < 1e-12 and abs(h1["alpha"] - (h1["ret"] - h1["bench"])) < 1e-12
    f0, f1 = dict(fx)[date(2026, 1, 5)], dict(fx)[date(2026, 2, 5)]
    assert abs(h1["usd"] - ((p1 / f1) / (e / f0) - 1)) < 1e-12
    assert all(row["horizons"][h]["state"] == "ok" for h in (1, 3, 6)) and row["horizons"][12]["state"] == "bekleniyor"
    assert row["horizons"][12]["date"] == "2027-01-05"
    assert row["now"] == stock[-1][1] and row["now_usd"] is not None


def test_pending_when_the_period_has_not_passed_and_us_has_no_usd():
    today = date(2026, 2, 20)
    stock = daily(date(2025, 12, 20), today, lambda i: 50 + i)
    rep = {**REPORT, "ticker": "NVDA", "market": "us"}
    row = tr.compute_row(rep, stock, stock, None, today)
    assert row["horizons"][1]["state"] == "ok" and row["horizons"][3]["state"] == "bekleniyor"
    assert row["now_usd"] is None and row["horizons"][1]["usd"] is None


def test_missing_prices_are_veri_yok():
    today = date(2026, 12, 9)
    assert tr.compute_row(REPORT, None, None, None, today)["state"] == "veri yok"
    late = daily(date(2026, 6, 1), today, lambda i: 10)                      # analiz gününden sonra başlıyor
    assert tr.compute_row(REPORT, late, None, None, today)["state"] == "veri yok"
    assert tr.compute_row({**REPORT, "analysis_date": None}, late, None, None, today)["state"] == "veri yok"
    stock = daily(date(2025, 12, 20), date(2026, 2, 12), lambda i: 10 + i)    # seri erken bitiyor
    row = tr.compute_row(REPORT, stock, None, None, today)
    assert row["horizons"][3]["state"] == "veri yok" and row["horizons"][1]["state"] == "ok"
    assert row["horizons"][1]["alpha"] is None                                # kıyas yoksa alfa yok


class Fake:
    def __init__(self, data):
        self.data, self.calls = data, []

    def closes(self, symbol, start, end):
        self.calls.append(symbol)
        return self.data.get(symbol)


def test_build_and_group_summary_with_small_sample_note():
    today = date(2026, 12, 9)
    up = daily(date(2025, 12, 20), today, lambda i: 100 + i)
    flat = daily(date(2025, 12, 20), today, lambda i: 100)
    prov = Fake({"KCHOL.IS": up, "THYAO.IS": flat, "XU100.IS": flat, "USDTRY=X": flat, "NVDA": up, "SPY": flat})
    reps = [REPORT,
            {**REPORT, "dir": "b", "ticker": "THYAO.IS", "rating": "Sell"},
            {**REPORT, "dir": "c", "ticker": "NVDA", "market": "us", "rating": "Hold"},
            {**REPORT, "dir": "d", "ticker": "ZZZ.IS", "rating": "Buy"}]
    rows = tr.build(reps, prov, today)
    assert rows[3]["state"] == "veri yok"
    assert prov.calls.count("USDTRY=X") == 1 and prov.calls.count("XU100.IS") == 1     # seriler tekrar çekilmez
    summary = {g["group"]: g for g in tr.group_summary(rows)}
    assert summary["Al"]["n"] == 2 and summary["Al"]["cols"][1]["n"] == 1 and summary["Al"]["cols"]["now"]["ret"] > 0
    assert summary["Sat"]["cols"]["now"]["ret"] == 0 and summary["Tut"]["n"] == 1
    assert all(g["small"] for g in summary.values())                                    # 10'un altında
    assert summary["Sat"]["cols"][12]["n"] == 0                                         # vade dolmadı: ortalamaya girmez


def test_vendor_price_parser_and_daily_cache(tmp_path):
    from app.db import Database
    from app.prices import VendorPrices, parse_closes

    csv_text = "# Stock data for X\n# n\nDate,Open,High,Low,Close,Volume\n2026-01-02,1,2,0.5,1.5,100\n2026-01-05,1,2,0.5,1.7,100\nbad,row\n"
    assert parse_closes(csv_text) == [(date(2026, 1, 2), 1.5), (date(2026, 1, 5), 1.7)]
    assert parse_closes("no data") == []
    calls = []
    vp = VendorPrices(Database(tmp_path / "p.sqlite"), fetch=lambda s, a, b: calls.append(s) or csv_text)
    assert vp.closes("X", date(2026, 1, 1), date(2026, 1, 9)) == parse_closes(csv_text)
    assert vp.closes("X", date(2026, 1, 1), date(2026, 1, 9)) == parse_closes(csv_text) and calls == ["X"]   # günlük önbellek
    broken = VendorPrices(Database(tmp_path / "q.sqlite"), fetch=lambda s, a, b: (_ for _ in ()).throw(RuntimeError("x")))
    assert broken.closes("X", date(2026, 1, 1), date(2026, 1, 9)) is None
