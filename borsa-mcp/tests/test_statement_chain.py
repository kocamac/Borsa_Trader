"""The BIST statement chain: borsapy -> Mynet (balance, income) -> Yahoo, its time budget and the per-table source."""
import asyncio
import time
from types import SimpleNamespace

import pytest

from models.unified_base import MarketType, PeriodType, StatementType
from providers import statement_chain as chain
from providers.market_router import MarketRouter

OK = {"tablo": [{"Kalem": "TOPLAM VARLIKLAR", "2026Q3": 10.0}, {"Kalem": "  Dönem Net Kar/Zararı", "2026Q3": 3.0}]}
INCOME = {"tablo": [{"Kalem": "Satış Gelirleri", "2026Q3": 5.0}]}


class Fake:
    """A provider whose three statement methods are scripted per kind."""

    def __init__(self, **script):
        self.script, self.calls = script, []

    def _method(self, name, kind):
        async def call(*a, **k):
            self.calls.append(kind)
            out = self.script[kind]
            if callable(out):
                out = await out(*a, **k)
            return out
        return call

    def __getattr__(self, name):
        kinds = {"get_bilanco": "balance", "get_kar_zarar": "income", "get_nakit_akisi": "cashflow"}
        if name in kinds:
            return self._method(name, kinds[name])
        if name == "get_statement_table":
            return self._method(name, name)
        raise AttributeError(name)


def _client(primary, mynet=None, yahoo=None):
    return SimpleNamespace(borsapy_provider=primary, mynet_provider=mynet or Fake(), yfinance_provider=yahoo or Fake())


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in ("BORSA_TEST_PRIMARY_DOWN", "BORSA_MYNET_STATEMENTS", "BORSA_STATEMENT_PRIMARY_BUDGET_S",
                 "BORSA_STATEMENT_MYNET_BUDGET_S", "BORSA_STATEMENT_TOTAL_BUDGET_S", "BORSA_STATEMENT_FIRST_TABLE_S",
                 "BORSA_STATEMENT_FALLBACK_RESERVE_S"):
        monkeypatch.delenv(name, raising=False)


async def _run(client, kinds=("balance", "income", "cashflow")):
    token = chain.start_budget()
    try:
        return {k: await chain.fetch_statement(client, k, "ABC", "quarterly", 8) for k in kinds}
    finally:
        chain.end_budget(token)


async def test_primary_that_works_is_used_and_labelled_and_nothing_else_is_asked():
    primary = Fake(balance=OK, income=INCOME, cashflow=OK)
    mynet, yahoo = Fake(), Fake()
    out = await _run(_client(primary, mynet, yahoo))
    assert {k: v["kaynak"] for k, v in out.items()} == {"balance": "borsapy", "income": "borsapy", "cashflow": "borsapy"}
    assert out["balance"]["tablo"] == OK["tablo"]
    assert mynet.calls == [] and yahoo.calls == []


async def test_primary_error_goes_to_mynet_for_balance_and_income_and_yahoo_for_cash_flow():
    down = {"error": "No financial data available"}
    primary = Fake(balance=down, income={"tablo": []}, cashflow=down)
    seen = {}

    async def mynet_table(ticker, kind, period, last_n, **kw):
        seen[kind] = kw
        return dict(OK if kind == "balance" else INCOME, kaynak="mynet", uyarilar=[])

    mynet = Fake(get_statement_table=mynet_table)
    yahoo = Fake(balance=OK, income=INCOME, cashflow={"tablo": [{"Kalem": "Operating Cash Flow", "2026Q3": 1.0}]})
    out = await _run(_client(primary, mynet, yahoo))
    assert {k: v["kaynak"] for k, v in out.items()} == {"balance": "mynet", "income": "mynet", "cashflow": "yfinance"}
    assert yahoo.calls == ["cashflow"]                                     # Mynet never asked for cash flow
    assert seen["income"]["reference"] == {"2026Q3": 3.0}                   # the balance sheet's net profit rides along
    assert seen["balance"]["delay_s"] >= 1.0                                # never faster than one request a second
    assert out["balance"]["uyarilar"][0].startswith("borsapy balance: No financial data")


async def test_mynet_failure_falls_through_to_yahoo():
    primary = Fake(balance={"error": "x"}, income={"error": "x"}, cashflow={"error": "x"})
    mynet = Fake(get_statement_table={"error": "bank layout"})
    yahoo = Fake(balance=OK, income=INCOME, cashflow=OK)
    out = await _run(_client(primary, mynet, yahoo))
    assert all(v["kaynak"] == "yfinance" for v in out.values())
    assert any("mynet balance: bank layout" in w for w in out["balance"]["uyarilar"])


async def test_a_slow_primary_is_cut_off_once_and_the_rest_of_the_chain_still_finishes(monkeypatch):
    monkeypatch.setenv("BORSA_STATEMENT_PRIMARY_BUDGET_S", "0.3")

    async def hang(*a, **k):
        await asyncio.sleep(30)

    primary = Fake(balance=hang, income=hang, cashflow=hang)
    mynet = Fake(get_statement_table=lambda *a, **k: asyncio.sleep(0, {"tablo": OK["tablo"], "kaynak": "mynet"}))
    yahoo = Fake(cashflow=OK)
    started = time.monotonic()
    out = await _run(_client(primary, mynet, yahoo))
    assert time.monotonic() - started < 3
    assert {k: v["kaynak"] for k, v in out.items()} == {"balance": "mynet", "income": "mynet", "cashflow": "yfinance"}
    assert primary.calls == ["balance"]            # the budget was spent on the first statement; the others skipped borsapy


# Time scaled 1:100 for the budget tests: first table 0.75 s (75 s), reserve 0.4 s, whole chain 2.0 s (200 s),
# client limit 2.4 s (240 s). The "slow tables" sleep for real, so the scenarios run in ~1.5 s.
@pytest.fixture
def scaled(monkeypatch):
    monkeypatch.setenv("BORSA_STATEMENT_FIRST_TABLE_S", "0.75")
    monkeypatch.setenv("BORSA_STATEMENT_FALLBACK_RESERVE_S", "0.4")
    monkeypatch.setenv("BORSA_STATEMENT_TOTAL_BUDGET_S", "2.0")
    monkeypatch.setattr(chain, "MIN_MYNET_S", 0.03)
    monkeypatch.setattr(chain, "MIN_TOTAL_S", 0.05)
    monkeypatch.setenv("BORSA_STATEMENT_MYNET_BUDGET_S", "0.45")
    return 2.4


def _after(seconds, value):
    async def call(*a, **k):
        await asyncio.sleep(seconds)
        return value
    return call


async def test_a_slow_but_working_primary_delivers_all_three_tables(scaled):
    # 50 s + 50 s + 40 s in real life: the old 90 s budget cut the third one off
    primary = Fake(balance=_after(0.5, OK), income=_after(0.5, INCOME), cashflow=_after(0.4, OK))
    mynet, yahoo = Fake(), Fake()
    started = time.monotonic()
    out = await _run(_client(primary, mynet, yahoo))
    assert {k: v["kaynak"] for k, v in out.items()} == {"balance": "borsapy", "income": "borsapy", "cashflow": "borsapy"}
    assert mynet.calls == [] and yahoo.calls == [] and time.monotonic() - started < scaled


async def test_a_stuck_first_table_moves_everything_to_the_fallbacks_inside_the_client_limit(scaled):
    hang = _after(30, OK)
    primary = Fake(balance=hang, income=hang, cashflow=hang)
    mynet = Fake(get_statement_table=lambda *a, **k: asyncio.sleep(0, {"tablo": OK["tablo"], "kaynak": "mynet"}))
    started = time.monotonic()
    out = await _run(_client(primary, mynet, Fake(cashflow=OK)))
    took = time.monotonic() - started
    assert {k: v["kaynak"] for k, v in out.items()} == {"balance": "mynet", "income": "mynet", "cashflow": "yfinance"}
    assert primary.calls == ["balance"] and 0.7 < took < scaled


async def test_primary_alive_on_the_first_table_then_stuck_on_the_second(scaled):
    primary = Fake(balance=_after(0.3, OK), income=_after(30, INCOME), cashflow=_after(30, OK))
    mynet = Fake(get_statement_table=lambda *a, **k: asyncio.sleep(0, {"tablo": INCOME["tablo"], "kaynak": "mynet"}))
    started = time.monotonic()
    out = await _run(_client(primary, mynet, Fake(cashflow=OK)))
    took = time.monotonic() - started
    assert {k: v["kaynak"] for k, v in out.items()} == {"balance": "borsapy", "income": "mynet", "cashflow": "yfinance"}
    assert primary.calls == ["balance", "income"]          # the second timeout dropped the primary for the third
    assert took < scaled


async def test_the_fallback_reserve_is_kept_back_from_a_slow_primary(scaled):
    # first table answers late (0.7 s), the second would need the rest of the chain: it is cut at total - reserve
    primary = Fake(balance=_after(0.7, OK), income=_after(30, INCOME), cashflow=_after(30, OK))
    started = time.monotonic()
    out = await _run(_client(primary, Fake(get_statement_table={"error": "x"}), Fake(cashflow=OK, income=INCOME)))
    assert out["balance"]["kaynak"] == "borsapy" and out["income"]["kaynak"] == "yfinance"
    assert time.monotonic() - started < 0.7 + (2.0 - 0.7 - 0.4) + 0.4


async def test_the_old_primary_budget_variable_still_caps_the_primary(monkeypatch, scaled):
    monkeypatch.setenv("BORSA_STATEMENT_PRIMARY_BUDGET_S", "0.3")
    primary = Fake(balance=_after(30, OK), income=_after(30, INCOME), cashflow=_after(30, OK))
    started = time.monotonic()
    await _run(_client(primary, Fake(get_statement_table={"error": "x"}), Fake(balance=OK, income=INCOME, cashflow=OK)))
    assert time.monotonic() - started < 1.0


async def test_defaults_leave_the_chain_well_inside_the_client_limit():
    assert chain.total_budget_s() == 200.0 and chain.first_table_s() == 75.0 and chain.reserve_s() == 40.0
    assert chain.primary_budget_s() == chain.total_budget_s()
    assert chain.total_budget_s() + 10 < 240.0          # client STATEMENT_TIMEOUT_SECONDS, with room for Yahoo's tail


async def test_test_switch_takes_the_primary_down_without_asking_it(monkeypatch):
    monkeypatch.setenv("BORSA_TEST_PRIMARY_DOWN", "1")
    primary = Fake(balance=OK, income=INCOME, cashflow=OK)
    mynet = Fake(get_statement_table={"tablo": OK["tablo"], "kaynak": "mynet"})
    out = await _run(_client(primary, mynet, Fake(cashflow=OK)))
    assert primary.calls == []
    assert out["balance"]["kaynak"] == "mynet" and out["cashflow"]["kaynak"] == "yfinance"


async def test_mynet_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("BORSA_MYNET_STATEMENTS", "0")
    primary = Fake(balance={"error": "x"})
    mynet = Fake(get_statement_table={"tablo": OK["tablo"], "kaynak": "mynet"})
    out = await _run(_client(primary, mynet, Fake(balance=OK)), kinds=("balance",))
    assert out["balance"]["kaynak"] == "yfinance" and mynet.calls == []


async def test_a_call_outside_any_budget_still_runs():
    out = await chain.fetch_statement(_client(Fake(balance=OK)), "balance", "ABC", "quarterly", None)
    assert out["kaynak"] == "borsapy"


# ----------------------------------------------------------------- router: per-table source in the answer

def _router(**methods):
    router = MarketRouter()
    router._client = SimpleNamespace(**methods)
    return router


async def test_metadata_and_each_statement_name_their_real_source():
    async def bilanco(sym, period, last_n=None):
        return dict(OK, kaynak="mynet", uyarilar=["borsapy balance: timed out"])

    async def kar_zarar(sym, period, last_n=None):
        return dict(INCOME, kaynak="mynet")

    async def nakit(sym, period, last_n=None):
        return dict(OK, kaynak="yfinance")

    res = await _router(get_bilanco=bilanco, get_kar_zarar=kar_zarar, get_nakit_akisi=nakit).get_financial_statements(
        "ABC", MarketType.BIST, StatementType.ALL, PeriodType.QUARTERLY, 8)
    assert [s["source"] for s in res["statements"]] == ["mynet", "mynet", "yfinance"]
    assert res["metadata"]["source"] == "mynet+yfinance"
    assert "balance: borsapy balance: timed out" in res["metadata"]["warnings"]


async def test_plain_primary_answer_keeps_the_old_single_source():
    async def bilanco(sym, period, last_n=None):
        return OK                                  # a client that does not say where it came from

    res = await _router(get_bilanco=bilanco).get_financial_statements(
        "ABC", MarketType.BIST, StatementType.BALANCE, PeriodType.QUARTERLY, 8)
    assert res["metadata"]["source"] == "borsapy" and res["statements"][0]["source"] == "borsapy"


def test_rendered_answer_carries_the_source_of_every_table():
    from providers.markdown_renderer import render_markdown
    payload = {"metadata": {"source": "mynet+yfinance"}, "statements": [
        {"symbol": "ABC", "statement_type": "balance", "period": "quarterly", "periods": ["2026Q3"],
         "data": {"TOPLAM VARLIKLAR": [1.0]}, "currency": "TRY", "source": "mynet"},
        {"symbol": "ABC", "statement_type": "cashflow", "period": "quarterly", "periods": ["2026Q3"],
         "data": {"X": [1.0]}, "currency": "TRY", "source": "yfinance"}]}
    text = render_markdown(payload)
    assert text.count("source: ") == 3 and "source: mynet+yfinance" in text
