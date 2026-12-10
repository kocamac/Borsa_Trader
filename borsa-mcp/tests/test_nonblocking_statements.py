"""A slow statement scrape must not stall the server's event loop.

Is Yatirim scrapes take 100+ s and borsapy/yfinance are synchronous libraries. Run directly on the
event loop they froze every other request, ``GET /health`` included (the container went
"unhealthy" mid-analysis). The scrapes now run on worker threads; these tests stand in a
``time.sleep`` for the scrape and watch a heartbeat on the same loop.
"""
import asyncio
import time
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from providers.borsapy_provider import BorsapyProvider
from providers.yfinance_provider import YahooFinanceProvider

SLOW = 0.6          # seconds the fake scrape blocks its thread
MAX_STALL = 0.25    # the longest the loop may go without running (a /health must answer within 1 s)


def _frame():
    return pd.DataFrame({"2026Q3": [1.0, 2.0]}, index=["Toplam Varlıklar", "Özkaynaklar"])


async def _longest_stall_during(coro):
    stalls, stop = [], asyncio.Event()

    async def heartbeat():
        last = time.monotonic()
        while not stop.is_set():
            await asyncio.sleep(0.02)
            now = time.monotonic()
            stalls.append(now - last)
            last = now

    beat = asyncio.create_task(heartbeat())
    await asyncio.sleep(0.05)
    result = await coro
    stop.set()
    await beat
    return result, max(stalls)


@pytest.mark.parametrize("method,kind", [("get_bilanco", "balance_sheet"), ("get_kar_zarar", "income_stmt"),
                                         ("get_nakit_akisi", "cashflow")])
async def test_borsapy_statements_do_not_block_the_loop(method, kind):
    provider = BorsapyProvider()

    def slow(ticker_kodu, period_type, statement_type, last_n=None):
        assert statement_type == kind
        time.sleep(SLOW)
        return _frame()

    with patch.object(provider, "_get_financial_data", side_effect=slow), \
         patch.object(provider, "_financial_statement_to_dict_list", return_value=[{"Kalem": "x"}]):
        result, stall = await _longest_stall_during(getattr(provider, method)("KCHOL", "quarterly", 8))
    assert result == {"tablo": [{"Kalem": "x"}]}
    assert stall < MAX_STALL, f"event loop stalled for {stall:.2f}s"


@pytest.mark.parametrize("method,prop", [("get_bilanco", "quarterly_balance_sheet"),
                                         ("get_kar_zarar", "quarterly_income_stmt"),
                                         ("get_nakit_akisi", "quarterly_cashflow")])
async def test_yahoo_fallback_statements_do_not_block_the_loop(method, prop):
    provider = YahooFinanceProvider()

    class SlowTicker:
        def __getattr__(self, name):
            if name == prop:
                time.sleep(SLOW)
                return _frame()
            raise AttributeError(name)

    with patch.object(provider, "_get_ticker", return_value=SlowTicker()), \
         patch.object(provider, "_financial_statement_to_dict_list", return_value=[{"Kalem": "x"}]):
        result, stall = await _longest_stall_during(getattr(provider, method)("KCHOL", "quarterly"))
    assert result == {"tablo": [{"Kalem": "x"}]}
    assert stall < MAX_STALL, f"event loop stalled for {stall:.2f}s"


async def test_errors_still_come_back_as_error_dicts():
    provider = BorsapyProvider()
    with patch.object(provider, "_get_financial_data", side_effect=RuntimeError("No financial data")):
        assert await provider.get_bilanco("KCHOL", "quarterly") == {"error": "No financial data"}
