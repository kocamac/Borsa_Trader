"""MynetProvider.get_statement_table against a fake HTTP client: request pacing, one attempt, failure memory."""
import asyncio
import time

import pytest

from providers import mynet_provider as mp
from providers.mynet_provider import MynetProvider

LIST_PAGE = '<html><body><a href="/borsa/hisseler/abc-ornek/" title="ABC Ornek Holding">ABC</a></body></html>'
ROOT = "https://finans.mynet.com/borsa/hisseler/abc-ornek"


def _options(kind, *periods):
    opts = "".join(f'<option value="{ROOT}/{kind}/{p}/1/">{p}</option>' for p in periods)
    return f'<html><body><select id="i">{opts}</select></body></html>'


def _page(rows):
    items = "".join(f'<li><strong>{k}</strong><span class="text-r">{v}</span></li>' for k, v in rows)
    return f'<html><body><div class="flex-list-1-col"><ul>{items}</ul></div></body></html>'


def _balance(total, net):
    return _page([("TOPLAM VARLIKLAR", f"{total},00"), ("Net Dönem Karı/Zararı", f"{net},00")])


def _income(parent):
    return _page([("Hasılat", "1000"), ("- Ana Ortaklık Payları", str(parent)), ("DÖNEM KARI/ZARARI", str(parent))])


class FakeResponse:
    def __init__(self, text, status=200):
        self.content, self.status_code = text.encode("utf-8"), status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeClient:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    async def get(self, url, **_):
        self.calls.append(url)
        page = self.pages.get(url)
        if isinstance(page, Exception):
            raise page
        return FakeResponse(page if page is not None else "<html></html>", 200 if page is not None else 404)


def _bilanco_pages():
    return {
        mp.MynetProvider.BASE_URL: LIST_PAGE,
        f"{ROOT}/bilanco/": _options("bilanco", "2026-9", "2026-6", "2026-3"),
        f"{ROOT}/bilanco/2026-9/1/": _balance("300", "30"),
        f"{ROOT}/bilanco/2026-6/1/": _balance("280", "20"),
        f"{ROOT}/bilanco/2026-3/1/": _balance("260", "10"),
    }


@pytest.fixture
def sleeps(monkeypatch):
    log = []
    real = asyncio.sleep

    async def fake_sleep(d, *a, **k):
        log.append(d)
        await real(0)

    monkeypatch.setattr(mp.asyncio, "sleep", fake_sleep)
    return log


async def test_balance_sheet_table_one_request_per_period_with_pauses(sleeps):
    client = FakeClient(_bilanco_pages())
    res = await MynetProvider(client).get_statement_table("abc", "balance", "quarterly", 8, delay_s=1.0)
    assert res["kaynak"] == "mynet" and res["uyarilar"] == []
    row = next(r for r in res["tablo"] if r["Kalem"] == "TOPLAM VARLIKLAR")
    assert row == {"Kalem": "TOPLAM VARLIKLAR", "2026Q3": 300.0, "2026Q2": 280.0, "2026Q1": 260.0}
    assert len(client.calls) == 5                    # stock list, period list, three periods; nothing twice
    assert len(set(client.calls)) == 5
    assert sleeps == [1.0, 1.0, 1.0, 1.0]            # a pause before every request after the first


async def test_income_needs_the_balance_sheet_and_drops_columns_that_do_not_tie(sleeps):
    pages = {
        mp.MynetProvider.BASE_URL: LIST_PAGE,
        f"{ROOT}/karzarar/": _options("karzarar", "2026-9", "2025-12"),
        f"{ROOT}/karzarar/2026-9/1/": _income(30),
        f"{ROOT}/karzarar/2025-12/1/": _income(20),
    }
    provider = MynetProvider(FakeClient(pages))
    assert "error" in await provider.get_statement_table("ABC", "income", "quarterly", 8, delay_s=0)   # no reference
    provider = MynetProvider(FakeClient(pages))
    res = await provider.get_statement_table("ABC", "income", "quarterly", 8, delay_s=0,
                                             reference={"2026Q3": 30.0, "2025Q4": 25.0})
    assert [k for k in res["tablo"][0] if k != "Kalem"] == ["2026Q3"]
    assert any("2025Q4" in w for w in res["uyarilar"])


async def test_a_failed_older_period_is_left_out_and_not_retried(sleeps):
    pages = _bilanco_pages()
    pages[f"{ROOT}/bilanco/2026-6/1/"] = RuntimeError("connection reset")
    client = FakeClient(pages)
    res = await MynetProvider(client).get_statement_table("ABC", "balance", "quarterly", 8, delay_s=0)
    assert [k for k in res["tablo"][0] if k != "Kalem"] == ["2026Q3", "2026Q1"]
    assert any("2026Q2" in w for w in res["uyarilar"])
    assert client.calls.count(f"{ROOT}/bilanco/2026-6/1/") == 1


async def test_failure_of_the_newest_period_ends_the_attempt_and_is_remembered(sleeps):
    pages = _bilanco_pages()
    pages[f"{ROOT}/bilanco/2026-9/1/"] = RuntimeError("boom")
    client = FakeClient(pages)
    provider = MynetProvider(client)
    first = await provider.get_statement_table("ABC", "balance", "quarterly", 8, delay_s=0)
    assert "error" in first
    n = len(client.calls)
    second = await provider.get_statement_table("ABC", "balance", "quarterly", 8, delay_s=0)
    assert "30 minutes" in second["error"] and len(client.calls) == n          # no request at all within 30 minutes
    provider._statement_failed["ABC"] -= 31 * 60
    await provider.get_statement_table("ABC", "balance", "quarterly", 8, delay_s=0)
    assert len(client.calls) > n                                              # asked again after the window


async def test_bank_layout_is_refused(sleeps):
    pages = _bilanco_pages()
    pages[f"{ROOT}/bilanco/2026-9/1/"] = _page([("AKTİF TOPLAMI", "9,00")])
    res = await MynetProvider(FakeClient(pages)).get_statement_table("ABC", "balance", "quarterly", 8, delay_s=0)
    assert "bank" in res["error"]


async def test_unknown_symbol_and_cash_flow_are_errors(sleeps):
    provider = MynetProvider(FakeClient(_bilanco_pages()))
    assert "could not be found" in (await provider.get_statement_table("ZZZ", "balance", "quarterly", delay_s=0))["error"]
    assert "no cashflow" in (await provider.get_statement_table("ABC", "cashflow", "quarterly", delay_s=0))["error"]


async def test_periods_that_do_not_fit_the_time_budget_are_reported(sleeps, monkeypatch):
    client = FakeClient(_bilanco_pages())
    clock = {"t": 1000.0}
    monkeypatch.setattr(mp.time, "monotonic", lambda: clock["t"])
    real_get = client.get

    async def slow_get(url, **k):
        clock["t"] += 4.0
        return await real_get(url, **k)

    client.get = slow_get
    res = await MynetProvider(client).get_statement_table("ABC", "balance", "quarterly", 8, budget_s=12.0, delay_s=0)
    assert [k for k in res["tablo"][0] if k != "Kalem"] == ["2026Q3"]
    assert any("süre bütçesine sığmadı" in w for w in res["uyarilar"])


async def test_annual_asks_for_december_statements_only(sleeps):
    pages = {
        mp.MynetProvider.BASE_URL: LIST_PAGE,
        f"{ROOT}/bilanco/": _options("bilanco", "2026-9", "2025-12", "2024-12"),
        f"{ROOT}/bilanco/2025-12/1/": _balance("200", "20"),
        f"{ROOT}/bilanco/2024-12/1/": _balance("150", "15"),
    }
    client = FakeClient(pages)
    res = await MynetProvider(client).get_statement_table("ABC", "balance", "annual", None, delay_s=0)
    assert [k for k in res["tablo"][0] if k != "Kalem"] == ["2025", "2024"]
    assert not any("2026-9" in c for c in client.calls)
