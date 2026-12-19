"""Daily-frequency portfolio maximum drawdown.

The bond, gold and metals legs only observe at month-ends, so between two
month-ends they are held flat while the Nasdaq 100 leg compounds on every
trading day. Rebalancing stays a month-end event per strategy. This yields the
portfolio's *daily* peak-to-trough drawdown, which is strictly at least as deep
as the month-end figure and catches intra-month extremes.

The RMB conversion multiplies by USD/CNY. Because that rate is a daily FRED
series (DEXCHUS) and the 2000-2002 drawdown window sits inside the 1994-2005
peg, callers may pass a constant ``fx``: the daily return ratio then reduces to
the USD price ratio, which is exact while the peg holds.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from .analysis import REBALANCE_MONTHS
from .calendar import month_end, month_range
from .data import fred_csv, pink_sheet_xlsx
from .model import GRAMS_PER_TROY_OUNCE, METAL_WEIGHTS, TARGET_WEIGHTS, bond_growth

NAMES = {"monthly": "月末再平衡", "quarterly": "季末再平衡", "annual": "年末再平衡",
         "buy_hold": "买入后持有"}


def effective_rate(deposits: dict[date, float], month: date) -> float:
    """Latest five-year deposit rate effective on or before ``month``."""
    rate = None
    for day in sorted(deposits):
        if day <= month:
            rate = deposits[day]
        else:
            break
    if rate is None:
        raise ValueError(f"no five-year deposit rate effective at {month:%Y-%m}")
    return rate


def proxy_levels(months: list[date], deposits: dict[date, float],
                 commodity: dict[str, dict[date, float]], fx: float):
    """Month-end levels for the bond, gold and metals proxy legs."""
    bond, gold, metals = {}, {}, {}
    blevel, prev_rate = 100.0, None
    mlevel, prev_prices = 100.0, None
    for m in months:
        rate = effective_rate(deposits, m)
        if prev_rate is not None:
            blevel *= bond_growth(prev_rate, rate)
        bond[m] = blevel
        prev_rate = rate
        gold[m] = commodity["gold"][m] * fx / GRAMS_PER_TROY_OUNCE
        prices = {k: commodity[k][m] for k in METAL_WEIGHTS}
        if prev_prices is not None:
            usd_growth = sum(w * prices[k] / prev_prices[k] for k, w in METAL_WEIGHTS.items())
            mlevel *= usd_growth  # constant fx: the fx growth factor cancels
        metals[m] = mlevel
        prev_prices = prices
    return bond, gold, metals


def _strategy_results(steps, scheduled_default=REBALANCE_MONTHS):
    """Run the drift-and-rebalance loop over precomputed daily steps.

    Each step is ``(day, growth: dict[str, float], rebalance: bool)``. The first
    step establishes the starting weights and date; growth is applied from the
    previous step to the current one.
    """
    results = {}
    for strategy, scheduled in scheduled_default.items():
        weights = dict(TARGET_WEIGHTS)
        nav = peak = 100.0
        peak_day = steps[0][0]
        max_dd, dd_peak, dd_trough = 0.0, steps[0][0], None
        for day, growth, rebalance in steps[1:]:
            nav *= sum(weights[k] * growth[k] for k in TARGET_WEIGHTS)
            total = sum(weights[k] * growth[k] for k in TARGET_WEIGHTS)
            weights = {k: weights[k] * growth[k] / total for k in TARGET_WEIGHTS}
            if rebalance and day.month in scheduled:
                weights = dict(TARGET_WEIGHTS)
            if nav > peak:
                peak, peak_day = nav, day
            drawdown = nav / peak - 1
            if drawdown < max_dd:
                max_dd, dd_peak, dd_trough = drawdown, peak_day, day
        results[strategy] = (nav, max_dd, dd_peak, dd_trough)
    return results


def daily_max_drawdowns(ndx_daily: list[tuple[date, float]], months: list[date],
                        bond: dict, gold: dict, metals: dict):
    """Daily max drawdown per strategy, holding the monthly legs flat intra-month."""
    growth = {}
    for i in range(1, len(months)):
        pm, m = months[i - 1], months[i]
        growth[m] = {"bond": bond[m] / bond[pm], "gold": gold[m] / gold[pm],
                     "metals": metals[m] / metals[pm]}
    days = sorted(ndx_daily)
    steps = []
    for i, (day, value) in enumerate(days):
        me = month_end(day)
        is_last = i == len(days) - 1 or month_end(days[i + 1][0]) != me
        steps.append((day, {"ndx": 1.0, "bond": 1.0, "gold": 1.0, "metals": 1.0}, False))
        if i:
            g = {"ndx": value / days[i - 1][1]}
            mg = growth.get(me, {}) if is_last else {}
            g["bond"] = mg.get("bond", 1.0)
            g["gold"] = mg.get("gold", 1.0)
            g["metals"] = mg.get("metals", 1.0)
            steps[-1] = (day, g, is_last)
    return _strategy_results(steps)


def monthly_max_drawdowns(months: list[date], ndx_monthly: dict[date, float],
                          bond: dict, gold: dict, metals: dict):
    """Month-end max drawdown per strategy, for comparison with the daily figure."""
    steps = []
    for i, m in enumerate(months):
        steps.append((m, {"ndx": 1.0, "bond": 1.0, "gold": 1.0, "metals": 1.0}, False))
        if i:
            pm = months[i - 1]
            steps[-1] = (m, {"ndx": ndx_monthly[m] / ndx_monthly[pm],
                             "bond": bond[m] / bond[pm], "gold": gold[m] / gold[pm],
                             "metals": metals[m] / metals[pm]}, True)
    return _strategy_results(steps)


def _deposit_rates(path: Path) -> dict[date, float]:
    rates = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            rates[date.fromisoformat(row["date"])] = float(row["value"])
    return rates


def run_from_files(ndx_path: Path, pink_path: Path, deposit_path: Path,
                   fx: float = 8.28, end: date = date(2025, 12, 31)) -> dict:
    """Load real daily NDX, Pink Sheet commodities and deposit rates, then run."""
    start = date(1986, 1, 1)
    ndx_daily = [(o.day, o.value) for o in fred_csv(ndx_path, "ndx")
                 if start <= o.day <= end]
    commodity = {key: {o.day: o.value for o in pink_sheet_xlsx(pink_path, key)}
                 for key in ("gold", "copper", "aluminum", "lead", "zinc")}
    months = month_range(date(1986, 1, 31), end)
    bond, gold, metals = proxy_levels(months, _deposit_rates(deposit_path), commodity, fx)
    ndx_monthly = {}
    for day, value in ndx_daily:
        ndx_monthly[month_end(day)] = value
    return {
        "daily": daily_max_drawdowns(ndx_daily, months, bond, gold, metals),
        "monthly": monthly_max_drawdowns(months, ndx_monthly, bond, gold, metals),
    }
