import pytest

from app import symbols as sy
from app.db import Database

NASDAQ = ("Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n"
          "AAPL|Apple Inc. - Common Stock|Q|N|N|100|N|N\nQQQ|Invesco QQQ Trust|G|N|N|100|Y|N\n"
          "ZZZZ|Test Co|G|Y|N|100|N|N\nAAPLW|Apple Warrants|G|N|N|100|N|N\nFile Creation Time: 1209202606:00||||||| \n")
OTHER = ("ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol\n"
         "BRK.B|Berkshire Hathaway Inc. Class B|N|BRK.B|N|100|N|BRK.B\nF|Ford Motor Company Common Stock|N|F|N|100|N|F\n"
         "XY$A|Pref|N|XY$A|N|100|N|XY$A\nFile Creation Time: 1209202607:00|||||| \n")
SEC = '{"0":{"cik_str":1,"ticker":"AAPL","title":"Apple Inc."},"1":{"cik_str":2,"ticker":"NEWC","title":"New Co Inc"}}'


def bist_text(codes):
    rows = "".join(f"{c}\t{n}\n" for c, n in codes)
    return f"## index\ncode: X\n## components\n```tsv\nsymbol\tname\n{rows}```\n"


BIST_ALL = [("KCHOL", "KOÇ HOLDİNG A.Ş."), ("ISCTR", "TÜRKİYE İŞ BANKASI A.Ş."), ("ASELS", "ASELSAN ELEKTRONİK SANAYİ VE TİCARET A.Ş."),
            ("THYAO", "TÜRK HAVA YOLLARI A.O."), ("SISE", "TÜRKİYE ŞİŞE VE CAM FABRİKALARI A.Ş."), ("ISGYO", "İŞ GAYRİMENKUL YATIRIM ORTAKLIĞI A.Ş.")]
MANY = BIST_ALL + [(f"T{i:03d}", f"TEST ŞİRKETİ {i}") for i in range(400)]


@pytest.fixture
def store(tmp_path):
    return sy.SymbolStore(Database(tmp_path / "t.sqlite"))


def fetch(url):
    if "nasdaqlisted" in url:
        return NASDAQ
    if "otherlisted" in url:
        return OTHER
    return SEC


def big_us():
    rows = "".join(f"S{i:04d}|Company {i}|Q|N|N|100|N|N\n" for i in range(3100))
    return NASDAQ + rows


def test_nasdaq_parse_drops_tests_and_marks_types():
    rows = {r["code"]: r for r in sy.parse_nasdaq_dir(NASDAQ, OTHER)}
    assert "ZZZZ" not in rows and "XY-A" not in rows and not any("$" in c for c in rows)
    assert rows["BRK-B"]["exchange"] == "NYSE"                      # Yahoo biçimi
    assert rows["QQQ"]["type"] == "etf" and rows["AAPLW"]["type"] == "other" and rows["AAPL"]["type"] == "stock"


def test_update_us_merges_sec_for_missing_and_keeps_old_list_on_a_short_answer(store):
    res = store.update_us(lambda u: big_us() if "nasdaqlisted" in u else (OTHER if "otherlisted" in u else SEC))
    assert res["ok"] and store.counts()["us"] > 3100
    assert store.get("NEWC", "us")                                   # SEC'ten tamamlandı
    before = store.counts()["us"]
    bad = store.update_us(fetch)                                     # kısa liste: reddedilir
    assert not bad["ok"] and store.counts()["us"] == before
    assert store.last_updates()["us"]["last"]["ok"] == 0 and "eski liste" in store.last_updates()["us"]["last"]["error"]


def test_update_bist_uses_index_components_and_sectors(store):
    def call(tool, args):
        assert tool == "get_index_data" and args["market"] == "bist" and args["include_components"]
        if args["code"] == "XUTUM":
            return bist_text(MANY)
        if args["code"] == "XBANK":
            return bist_text([("ISCTR", "x")])
        raise RuntimeError("endeks yok")                             # eksik sektör endeksi güncellemeyi bozmaz

    res = store.update_bist(call)
    assert res["ok"] and res["count"] == len(MANY)
    assert store.get("ISCTR", "bist")["sector"] == "Bankacılık" and store.get("KCHOL", "bist")["sector"] is None


def test_removed_symbols_become_inactive_not_deleted(store):
    store.update_bist(lambda t, a: bist_text(MANY) if a["code"] == "XUTUM" else "")
    store.update_bist(lambda t, a: bist_text(MANY[1:]) if a["code"] == "XUTUM" else "")
    row = store.get("KCHOL", "bist")
    assert row and row["active"] == 0
    assert store.search("kchol") == []


@pytest.fixture
def loaded(store):
    store.update_bist(lambda t, a: bist_text(MANY) if a["code"] == "XUTUM" else "")
    store.update_us(lambda u: big_us() if "nasdaqlisted" in u else (OTHER if "otherlisted" in u else SEC))
    return store


@pytest.mark.parametrize("query,expected", [
    ("kchol", "KCHOL"), ("KCHOL", "KCHOL"), ("koç", "KCHOL"), ("koc holding", "KCHOL"), ("KOÇ", "KCHOL"),
    ("is bankasi", "ISCTR"), ("İŞ BANKASI", "ISCTR"), ("iş bankası", "ISCTR"), ("sise", "SISE"), ("şişe", "SISE"),
    ("turk hava", "THYAO"), ("apple", "AAPL"), ("berkshire", "BRK-B"),
])
def test_turkish_character_insensitive_search(loaded, query, expected):
    codes = [r["code"] for r in loaded.search(query)]
    assert expected in codes[:5], (query, codes)


def test_search_orders_exact_code_first_filters_markets_and_caps_at_20(loaded):
    assert loaded.search("F")[0]["code"] == "F"
    assert {r["market"] for r in loaded.search("is", "bist")} == {"bist"}
    assert {r["market"] for r in loaded.search("apple", "us")} == {"us"} and loaded.search("apple", "bist") == []
    assert len(loaded.search("company")) == 20 and len(loaded.search("test")) <= 20
    assert loaded.search("") == [] and loaded.search("   ") == []
    assert all(r["type"] != "other" for r in loaded.search("apple"))     # varant listede önerilmez
    assert loaded.search("AAPLW")[0]["code"] == "AAPLW"                  # ama kodu yazılırsa bulunur


def test_search_is_fast_on_a_full_sized_list(store):
    import time

    store.replace_market("us", [{"code": f"S{i:05d}", "name": f"Sirket Anonim {i}", "type": "stock"} for i in range(12000)], 100)
    start = time.perf_counter()
    for q in ("sirket", "s0", "anonim 99", "zzz"):
        store.search(q)
    assert (time.perf_counter() - start) / 4 < 0.1


def test_sql_wildcards_in_the_query_are_literal(loaded):
    assert loaded.search("%") == [] and loaded.search("_") == []


def test_manual_update_cooldown_and_staleness(store):
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
    assert store.manual_allowed(now) == (True, 0)
    store.mark_manual(now)
    ok, wait = store.manual_allowed(now + timedelta(minutes=10))
    assert not ok and 49 * 60 <= wait <= 50 * 60
    assert store.manual_allowed(now + timedelta(minutes=61))[0]
    assert store.is_stale("bist", now)                               # hiç liste yok


def test_code_mapping():
    assert sy.analysis_symbol("kchol", "bist") == "KCHOL.IS" and sy.analysis_symbol("NVDA", "us") == "NVDA"
    assert sy.split_symbol("KCHOL.IS") == ("KCHOL", "bist") and sy.split_symbol("BRK-B") == ("BRK-B", "us")
