"""Karar takibi: yalnız fiyat verisiyle (LLM yok). Yorum cümlesi üretmez, rakamları gösterir."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from .prices import BENCHMARKS, USDTRY, PriceProvider, Series
from .reports import GROUP_LABEL, GROUP_ORDER, rating_group
from .textutil import today_istanbul

HORIZONS = (1, 3, 6, 12)
MIN_SAMPLE = 10
GAP_DAYS = 7           # hedef güne en çok bu kadar gün sonraki kapanış kullanılır


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def on_or_before(series: Series, d: date) -> tuple[date, float] | None:
    best = None
    for day, close in series:
        if day <= d:
            best = (day, close)
        else:
            break
    return best


def on_or_after(series: Series, d: date, limit_days: int = GAP_DAYS) -> tuple[date, float] | None:
    for day, close in series:
        if day >= d:
            return (day, close) if (day - d).days <= limit_days else None
    return None


def _ret(a: float | None, b: float | None) -> float | None:
    return None if not a or b is None else b / a - 1


def _fx_adjust(price: float | None, fx: float | None) -> float | None:
    return None if price is None or not fx else price / fx


def compute_row(report: dict, series: Series | None, bench: Series | None, fx: Series | None, today: date | None = None) -> dict:
    today = today or today_istanbul()
    row = {"dir": report["dir"], "ticker": report["ticker"], "market": report["market"], "rating": report.get("rating"),
           "group": rating_group(report.get("rating")), "analysis_date": report.get("analysis_date"),
           "sc_total": report.get("sc_total"), "sc_band": report.get("sc_band"), "sc_conf": report.get("sc_conf"),
           "sc_version": report.get("sc_version"), "sc_uncertainty": report.get("sc_uncertainty"),
           "created_at": report.get("created_at"), "track_state": "sayilir",
           "entry": None, "now": None, "now_ret": None, "now_bench": None, "now_alpha": None, "now_usd": None,
           "horizons": {h: {"state": "veri yok"} for h in HORIZONS}, "state": "ok"}
    try:
        d0 = date.fromisoformat(report["analysis_date"])
    except (TypeError, ValueError, KeyError):
        row["state"] = "veri yok"
        return row
    if not series:
        row["state"] = "veri yok"
        return row
    e = on_or_before(series, d0)
    if not e or (d0 - e[0]).days > GAP_DAYS:
        row["state"] = "veri yok"
        return row
    entry_date, entry = e
    row["entry"] = entry
    last_day, last = series[-1]
    row["now"] = last
    row["now_ret"] = _ret(entry, last)
    b0 = on_or_before(bench, d0)[1] if bench and on_or_before(bench, d0) else None
    fx0 = on_or_before(fx, d0)[1] if fx and on_or_before(fx, d0) else None
    use_fx = report["market"] == "bist"

    def summarize(price_t, day_t, bench_series, fx_series) -> dict:
        ret = _ret(entry, price_t)
        bt = on_or_before(bench_series, day_t) if bench_series else None
        b = _ret(b0, bt[1]) if bt and b0 else None
        out = {"ret": ret, "bench": b, "alpha": None if ret is None or b is None else ret - b, "usd": None}
        if use_fx and fx_series and fx0:
            ft = on_or_before(fx_series, day_t)
            if ft:
                out["usd"] = _ret(_fx_adjust(entry, fx0), _fx_adjust(price_t, ft[1]))
        return out

    now = summarize(last, last_day, bench, fx)
    row["now_bench"], row["now_alpha"], row["now_usd"] = now["bench"], now["alpha"], now["usd"]
    for h in HORIZONS:
        target = add_months(d0, h)
        if target > today:
            row["horizons"][h] = {"state": "bekleniyor", "date": target.isoformat()}
            continue
        hit = on_or_after(series, target)
        if not hit:
            row["horizons"][h] = {"state": "veri yok", "date": target.isoformat()}
            continue
        row["horizons"][h] = {"state": "ok", "date": hit[0].isoformat(), **summarize(hit[1], hit[0], bench, fx)}
    return row


def build(reports: list[dict], provider: PriceProvider, today: date | None = None) -> list[dict]:
    today = today or today_istanbul()
    rows = []
    cache: dict[str, Series | None] = {}

    def get(symbol: str, start: date) -> Series | None:
        key = f"{symbol}|{start}"
        if key not in cache:
            cache[key] = provider.closes(symbol, start, today)
        return cache[key]

    starts: dict[str, date] = {}
    for r in reports:
        try:
            d = date.fromisoformat(r["analysis_date"]) - timedelta(days=GAP_DAYS + 3)
        except (TypeError, ValueError):
            continue
        for sym in (r["ticker"], BENCHMARKS[r["market"]]) + ((USDTRY,) if r["market"] == "bist" else ()):
            starts[sym] = min(starts.get(sym, d), d)
    for r in reports:
        sym = r["ticker"]
        if sym not in starts:
            rows.append(compute_row(r, None, None, None, today))
            continue
        series = get(sym, starts[sym])
        bench = get(BENCHMARKS[r["market"]], starts[BENCHMARKS[r["market"]]])
        fx = get(USDTRY, starts[USDTRY]) if r["market"] == "bist" else None
        rows.append(compute_row(r, series, bench, fx, today))
    return rows


def _avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def group_summary(rows: list[dict]) -> list[dict]:
    """Karar grubuna göre ortalama getiri/alfa: şimdi ve her vade için, koşu sayısıyla. Yalnız SAYILAN koşular
    (`track_state` yoksa hepsi sayılır)."""
    out = []
    for g in GROUP_ORDER:
        mine = [r for r in rows if r["group"] == g and r.get("track_state", "sayilir") == "sayilir"]
        out.append({"group": g, "label": GROUP_LABEL[g], **_summarize(mine)})
    return out


# ------------------------------------------------------------------ sayım kuralları
def classify(reports: list[dict]) -> dict[str, dict]:
    """Her koşu için takipteki durumu: {state: 'sayilir'|'disarida'|'yerine', reason, auto, can_include}.

    Sıra: (1) aynı hisse + aynı analiz tarihinde yalnız SON tamamlanmış koşu sayılır, öncekiler 'yerine';
    (2) elle işaret ('exclude' çıkarır, 'include' dahil eder); (3) otomatik dışlama: veri güveni Düşük ya da
    çekirdek kalemlerin (fiyat, bilanço, gelir tablosu) tamamı yedek/yok; skor kartı yoksa aynı kural kapsam
    tablosundan, tablo da yoksa hesap dışı.
    """
    last: dict[tuple, dict] = {}
    for r in reports:
        if r.get("stopped") or r.get("quick_model") == "sahte" or not r.get("analysis_date"):
            continue
        key = (r["ticker"], r["analysis_date"])
        if key not in last or (r["created_at"], r["dir"]) > (last[key]["created_at"], last[key]["dir"]):
            last[key] = r
    out = {}
    for r in reports:
        if r.get("stopped"):
            out[r["dir"]] = {"state": "disarida", "reason": "Koşu yarıda durduruldu.", "auto": True, "can_include": False}
            continue
        if r.get("quick_model") == "sahte" or not r.get("analysis_date"):
            out[r["dir"]] = {"state": "disarida", "reason": "Analiz tarihi yok ya da deneme koşusu.", "auto": True, "can_include": False}
            continue
        nxt = last[(r["ticker"], r["analysis_date"])]
        if nxt["dir"] != r["dir"]:
            out[r["dir"]] = {"state": "yerine", "reason": "Aynı gün için daha sonraki bir koşu sayılıyor.", "auto": True, "can_include": False}
            continue
        reason = auto_exclusion(r)
        mode = r.get("track_mode")
        if mode == "exclude":
            out[r["dir"]] = {"state": "disarida", "reason": "Elle takipten çıkarıldı.", "auto": False, "can_include": True, "manual": True}
        elif mode == "include":
            out[r["dir"]] = {"state": "sayilir", "reason": ("Elle dahil edildi (otomatik: " + reason + ")") if reason else "", "auto": False,
                             "can_include": False, "manual": True}
        elif reason:
            out[r["dir"]] = {"state": "disarida", "reason": reason, "auto": True, "can_include": True}
        else:
            out[r["dir"]] = {"state": "sayilir", "reason": "", "auto": True, "can_include": False}
    return out


def auto_exclusion(r: dict) -> str | None:
    card = r.get("scorecard")
    core = r.get("core") or "yok"
    if card and card.get("confidence") == "Düşük":
        return "Veri güveni düşük."
    if core == "yedek":
        return "Çekirdek veri kalemlerinin tamamı yedek kaynaktan geldi ya da hiç gelmedi."
    if not card and core == "yok":
        return "Skor kartı ve veri kapsamı tablosu yok (eski koşu); veri kalitesi bilinmiyor."
    return None


def _summarize(mine: list[dict]) -> dict:
    cols = {}
    for key in ("now",) + HORIZONS:
        if key == "now":
            rets = [r["now_ret"] for r in mine if r["now_ret"] is not None]
            alphas = [r["now_alpha"] for r in mine if r["now_alpha"] is not None]
        else:
            ok = [r["horizons"][key] for r in mine if r["horizons"][key]["state"] == "ok"]
            rets = [h["ret"] for h in ok if h["ret"] is not None]
            alphas = [h["alpha"] for h in ok if h["alpha"] is not None]
        cols[key] = {"n": len(rets), "ret": _avg(rets), "alpha": _avg(alphas)}
    return {"n": len(mine), "small": len(mine) < MIN_SAMPLE, "cols": cols}


def band_summary(rows: list[dict]) -> list[dict]:
    """Puan bandına göre özet; yalnız SAYILAN koşular, her skor sürümü ayrı bölüm (sürümler karıştırılmaz)."""
    from .reports import BAND_ORDER

    versions = sorted({r["sc_version"] for r in rows if r.get("sc_version") is not None and r["track_state"] == "sayilir"})
    out = []
    for v in versions:
        items = []
        for band in BAND_ORDER:
            mine = [r for r in rows if r["track_state"] == "sayilir" and r.get("sc_version") == v and r.get("sc_band") == band]
            if mine:
                items.append({"band": band, **_summarize(mine)})
        out.append({"version": v, "entries": items})
    return out
