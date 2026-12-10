"""The BIST financial statement source chain and its time budget.

    balance sheet, income statement:  borsapy (İş Yatırım) -> Mynet -> Yahoo
    cash flow:                        borsapy (İş Yatırım) -> Yahoo        (Mynet has no cash flow page)

A step is skipped to the next one when it errors, returns nothing, or runs out of its time budget. The budget
exists because the client gives up on the whole call after 180 s: borsapy used to be able to hold the call
until then, and the Yahoo fallback never got its turn. The three statements of one symbol share one
``StatementBudget``; the primary source gets ``BORSA_STATEMENT_PRIMARY_BUDGET_S`` (default 90 s) in total, Mynet
``BORSA_STATEMENT_MYNET_BUDGET_S`` (45 s) in total and the whole chain ``BORSA_STATEMENT_TOTAL_BUDGET_S``
(150 s). A borsapy fetch that overruns cannot be killed (it runs on a worker thread); its answer is dropped
and the loop stays free.

Every answer carries ``kaynak`` (``borsapy`` / ``mynet`` / ``yfinance``) and, where something was left out,
``uyarilar``. ``BORSA_TEST_PRIMARY_DOWN=1`` makes the primary step fail at once (tests of the fallbacks
without touching İş Yatırım); it is off unless set, and ``BORSA_MYNET_STATEMENTS=0`` switches the Mynet step off.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import time
from typing import Any, Dict, Optional

from providers import mynet_statements as stmts

logger = logging.getLogger(__name__)

KINDS = {"balance": "get_bilanco", "income": "get_kar_zarar", "cashflow": "get_nakit_akisi"}
MYNET_KINDS = ("balance", "income")


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def primary_budget_s() -> float:
    return _env_float("BORSA_STATEMENT_PRIMARY_BUDGET_S", 90.0)


def mynet_budget_s() -> float:
    return _env_float("BORSA_STATEMENT_MYNET_BUDGET_S", 45.0)


def total_budget_s() -> float:
    return _env_float("BORSA_STATEMENT_TOTAL_BUDGET_S", 150.0)


def mynet_delay_s() -> float:
    return max(1.0, _env_float("BORSA_STATEMENT_MYNET_DELAY_S", 1.0))   # never faster than one request a second


def mynet_enabled() -> bool:
    return (os.environ.get("BORSA_MYNET_STATEMENTS", "1").strip().lower() not in ("0", "false", "no", "off"))


def primary_forced_down() -> bool:
    return (os.environ.get("BORSA_TEST_PRIMARY_DOWN", "").strip().lower() in ("1", "true", "yes", "on"))


class StatementBudget:
    """Time left per step for the statements of one symbol, plus the balance sheet kept for the income check."""

    def __init__(self, primary_s: Optional[float] = None, mynet_s: Optional[float] = None, total_s: Optional[float] = None):
        now = time.monotonic()
        self.primary_deadline = now + (primary_budget_s() if primary_s is None else primary_s)
        self.total_deadline = now + (total_budget_s() if total_s is None else total_s)
        self.mynet_left_s = mynet_budget_s() if mynet_s is None else mynet_s
        self.balance_table: Optional[list] = None

    def primary_left(self) -> float:
        return max(0.0, min(self.primary_deadline, self.total_deadline) - time.monotonic())

    def total_left(self) -> float:
        return max(0.0, self.total_deadline - time.monotonic())


_current: contextvars.ContextVar[Optional[StatementBudget]] = contextvars.ContextVar("statement_budget", default=None)


def start_budget(**kwargs) -> contextvars.Token:
    """Open a budget for the statements of one symbol (the caller resets it with ``end_budget``)."""
    return _current.set(StatementBudget(**kwargs))


def end_budget(token: contextvars.Token) -> None:
    _current.reset(token)


def current_budget() -> StatementBudget:
    """The budget of the running symbol; a call made outside any gets a budget of its own."""
    return _current.get() or StatementBudget()


def _usable(result: Any) -> bool:
    return isinstance(result, dict) and not result.get("error") and bool(result.get("tablo"))


async def fetch_statement(client, kind: str, ticker: str, period_type: str, last_n: Optional[int]) -> Dict[str, Any]:
    """One statement through the chain. ``client`` is the BorsaApiClient (its providers do the fetching)."""
    budget = current_budget()
    primary = getattr(client.borsapy_provider, KINDS[kind])
    notes = []

    # 1. primary
    result: Dict[str, Any]
    if primary_forced_down():
        result = {"error": "primary source switched off for testing (BORSA_TEST_PRIMARY_DOWN)"}
    elif budget.primary_left() <= 0:
        result = {"error": "primary source time budget already used up"}
    else:
        try:
            result = await asyncio.wait_for(primary(ticker, period_type, last_n), timeout=budget.primary_left())
        except asyncio.TimeoutError:
            logger.warning("borsapy %s for %s did not answer within its time budget; trying the next source", kind, ticker)
            result = {"error": "primary source timed out"}
            budget.primary_deadline = 0.0   # the other statements of this symbol skip it too
    if _usable(result):
        result = dict(result, kaynak="borsapy")
        if kind == "balance":
            budget.balance_table = result["tablo"]
        return result
    notes.append(f"borsapy {kind}: {result.get('error') or 'boş tablo'}")
    logger.warning("borsapy %s failed for %s (%s)", kind, ticker, notes[-1])

    # 2. Mynet (balance sheet and income statement only)
    if kind in MYNET_KINDS and mynet_enabled() and budget.mynet_left_s > 3 and budget.total_left() > 5:
        reference = stmts.reference_net_income(budget.balance_table) if kind == "income" else None
        started = time.monotonic()
        try:
            alt = await client.mynet_provider.get_statement_table(
                ticker, kind, period_type, last_n,
                budget_s=min(budget.mynet_left_s, budget.total_left()), delay_s=mynet_delay_s(), reference=reference)
        except Exception as exc:  # noqa: BLE001
            alt = {"error": f"{type(exc).__name__}: {exc}"}
        budget.mynet_left_s -= time.monotonic() - started
        if _usable(alt):
            alt["uyarilar"] = notes + list(alt.get("uyarilar") or [])
            if kind == "balance":
                budget.balance_table = alt["tablo"]
            return alt
        notes.append(f"mynet {kind}: {alt.get('error') or 'boş tablo'}")

    # 3. Yahoo
    try:
        alt = await asyncio.wait_for(
            getattr(client.yfinance_provider, KINDS[kind])(ticker, period_type), timeout=max(10.0, budget.total_left()))
    except asyncio.TimeoutError:
        alt = {"error": "yahoo timed out"}
    if isinstance(alt, dict):
        alt = dict(alt, kaynak="yfinance", uyarilar=notes + list(alt.get("uyarilar") or []))
        if kind == "balance" and _usable(alt):
            budget.balance_table = alt["tablo"]
    return alt
