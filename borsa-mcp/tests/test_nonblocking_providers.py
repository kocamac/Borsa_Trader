"""Profile, quote, price, FX and the other synchronous provider calls must not hold the event loop.

Every tool runs on one asyncio loop. ``async def`` provider methods that call borsapy/yfinance without
awaiting froze it for the whole call (a cold company profile takes 40-80 s): concurrent requests,
``/health`` included, timed out behind it. These tests put a ``time.sleep`` where the blocking call is
and watch a heartbeat on the same loop; the last one runs four calls together.
"""
import asyncio
import time
from unittest.mock import patch

import pytest

from providers.borsapy_bond_provider import BorsapyBondProvider
from providers.borsapy_provider import BorsapyProvider
from providers.offload import offload
from providers.yfinance_provider import YahooFinanceProvider

SLOW = 0.6
MAX_STALL = 0.25


async def _stall_during(*coros):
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
    t0 = time.monotonic()
    results = await asyncio.gather(*coros)
    elapsed = time.monotonic() - t0
    stop.set()
    await beat
    return results, max(stalls), elapsed


class _SlowTicker:
    """A ticker whose every property read blocks, like the real network-backed objects."""
    def __getattr__(self, name):
        time.sleep(SLOW)
        return {} if name == "info" else object()


@pytest.mark.parametrize("method,args", [
    ("get_sirket_bilgileri", ("KCHOL",)),
    ("get_hizli_bilgi", ("KCHOL",)),
    ("get_analist_verileri", ("KCHOL",)),
    ("get_temettu_ve_aksiyonlar", ("KCHOL",)),
    ("get_kazanc_takvimi", ("KCHOL",)),
])
@pytest.mark.parametrize("cls", [BorsapyProvider, YahooFinanceProvider])
async def test_company_calls_do_not_block_the_loop(cls, method, args):
    provider = cls()
    with patch.object(provider, "_get_ticker", return_value=_SlowTicker()):
        _, stall, _ = await _stall_during(getattr(provider, method)(*args))
    assert stall < MAX_STALL, f"{cls.__name__}.{method} held the event loop for {stall:.2f}s"


async def test_price_history_does_not_block_the_loop():
    provider = BorsapyProvider()

    def slow_history(*a, **k):
        time.sleep(SLOW)
        raise RuntimeError("stop here")

    with patch.object(provider, "_history_with_retry", side_effect=slow_history), \
         patch.object(provider, "_get_ticker", return_value=_SlowTicker()):
        _, stall, _ = await _stall_during(provider.get_finansal_veri("KCHOL"))
    assert stall < MAX_STALL, f"price history held the event loop for {stall:.2f}s"


async def test_bond_yield_does_not_block_the_loop():
    provider = BorsapyBondProvider()
    with patch("providers.borsapy_bond_provider.bp") as bp:
        bp.risk_free_rate.side_effect = lambda *a, **k: time.sleep(SLOW)
        bp.Bond.side_effect = lambda *a, **k: time.sleep(SLOW)
        _, stall, _ = await _stall_during(provider.get_10y_tahvil_faizi())
    assert stall < MAX_STALL, f"bond yield held the event loop for {stall:.2f}s"


async def test_four_concurrent_calls_finish_together_not_one_after_another():
    """The analysts ask for profile, quote, price and a second profile at once."""
    provider = BorsapyProvider()
    with patch.object(provider, "_get_ticker", return_value=_SlowTicker()):
        _, stall, elapsed = await _stall_during(
            provider.get_sirket_bilgileri("KCHOL"), provider.get_hizli_bilgi("KCHOL"),
            provider.get_analist_verileri("KCHOL"), provider.get_sirket_bilgileri("THYAO"))
    assert stall < MAX_STALL
    assert elapsed < SLOW * 3, f"calls ran one after another ({elapsed:.2f}s)"


async def test_offload_passes_errors_and_values_through_and_rejects_a_real_await():
    @offload
    async def ok(x):
        return x * 2

    @offload
    async def boom():
        raise ValueError("kept")

    @offload
    async def awaits():
        await asyncio.sleep(0)

    assert await ok(21) == 42
    with pytest.raises(ValueError, match="kept"):
        await boom()
    with pytest.raises(RuntimeError, match="never await"):
        await awaits()
