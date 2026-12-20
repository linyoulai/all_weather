"""Portfolio accounting, drawdown events and overlap statistics."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date
from statistics import StatisticsError, correlation, mean, stdev

from .calendar import months_between
from .data import DataError
from .model import AssetPoint, MarketData, TARGET_WEIGHTS

BENCHMARKS = {"bond": "cba05201", "gold": "au9999", "metals": "imci"}
BASE = 100.0


@dataclass(frozen=True)
class Strategy:
    label: str
    target_weights: dict[str, float]
    rebalance_months: frozenset[int]


STRATEGIES = {
    "monthly": Strategy("月末再平衡", TARGET_WEIGHTS, frozenset(range(1, 13))),
    "quarterly": Strategy("季末再平衡", TARGET_WEIGHTS, frozenset((3, 6, 9, 12))),
    "annual": Strategy("年末再平衡", TARGET_WEIGHTS, frozenset((12,))),
    "buy_hold": Strategy("买入后持有", TARGET_WEIGHTS, frozenset()),
    "annual_ndx_bond": Strategy("纳指 100 / 国开债 50/50（年末再平衡）",
                                {"bond": 0.5, "ndx": 0.5}, frozenset((12,))),
}


@dataclass(frozen=True)
class PortfolioPoint:
    nav: float
    monthly_return: float | None
    rebalanced: bool
    ending_weights: dict[str, float]


@dataclass(frozen=True)
class Drawdown:
    peak: date
    trough: date
    recovery: date | None
    depth: float
    through: date

    def fields(self) -> dict:
        return {
            **asdict(self),
            "status": "已修复" if self.recovery else "尚未修复",
            "peak_to_recovery_months": months_between(self.peak, self.recovery) if self.recovery else None,
            "trough_to_recovery_months": months_between(self.trough, self.recovery) if self.recovery else None,
            "peak_to_through_months": months_between(self.peak, self.through),
            "trough_to_through_months": months_between(self.trough, self.through),
        }

    @property
    def duration(self) -> int:
        return months_between(self.peak, self.through)


EVENT_FIELDS = (
    "peak", "trough", "recovery", "depth", "through", "status",
    "peak_to_recovery_months", "trough_to_recovery_months",
    "peak_to_through_months", "trough_to_through_months",
)


def backtest(market: MarketData) -> dict[str, list[PortfolioPoint]]:
    return portfolio_paths(market.months, market.assets, set(market.months))


def portfolio_paths(days: list[date], assets: dict[str, dict[date, AssetPoint]],
                    month_closes: set[date]) -> dict[str, list[PortfolioPoint]]:
    portfolios = {
        key: [PortfolioPoint(BASE, None, False, strategy.target_weights.copy())]
        for key, strategy in STRATEGIES.items()
    }
    for previous, day in zip(days, days[1:]):
        growth = {key: points[day].level_cny / points[previous].level_cny
                  for key, points in assets.items()}
        for key, strategy in STRATEGIES.items():
            last = portfolios[key][-1]
            positions = {asset: weight * growth[asset] for asset, weight in last.ending_weights.items()}
            multiplier = math.fsum(positions.values())
            nav = last.nav * multiplier
            if not math.isfinite(nav) or nav <= 0:
                raise DataError(f"{key}: invalid net asset value on {day}")
            rebalance = day in month_closes and day.month in strategy.rebalance_months
            weights = (strategy.target_weights.copy() if rebalance
                       else {asset: value / multiplier for asset, value in positions.items()})
            portfolios[key].append(
                PortfolioPoint(nav, multiplier - 1, rebalance, weights)
            )
    return portfolios


def relative_returns(values: list[float]) -> list[float]:
    return [current / previous - 1 for previous, current in zip(values, values[1:])]


def drawdowns(months: list[date], values: list[float]) -> list[Drawdown]:
    peak, peak_nav = months[0], values[0]
    trough = None
    depth = 0.0
    events = []
    for month, nav in zip(months[1:], values[1:]):
        if nav >= peak_nav or math.isclose(nav, peak_nav, rel_tol=1e-12):
            if trough is not None:
                events.append(Drawdown(peak, trough, month, depth, month))
                trough, depth = None, 0.0
            peak, peak_nav = month, max(peak_nav, nav)
        else:
            change = nav / peak_nav - 1
            if change < depth:
                trough, depth = month, change
    if trough is not None:
        events.append(Drawdown(peak, trough, None, depth, months[-1]))
    return events


def sample_std(values: list[float]) -> float | None:
    return stdev(values) if len(values) >= 2 else None


def downside_deviation(returns: list[float], target: float) -> float | None:
    """Root-mean-square of monthly shortfalls below the target return."""
    downside = [min(r - target, 0.0) for r in returns]
    if not downside:
        return None
    return math.sqrt(sum(d * d for d in downside) / len(downside))


def performance(months: list[date], values: list[float], rate: float) -> tuple[dict, list[Drawdown]]:
    if not math.isfinite(rate) or rate <= -1:
        raise DataError("annual risk-free rate must be finite and greater than -1")
    returns = relative_returns(values)
    events = drawdowns(months, values)
    deepest = min(events, key=lambda e: e.depth, default=None)
    longest = max(events, key=lambda e: (e.duration, -e.depth), default=None)
    std = sample_std(returns)
    monthly_risk_free = math.expm1(math.log1p(rate) / 12)
    cagr = (values[-1] / values[0]) ** (12 / len(returns)) - 1
    max_drawdown = deepest.depth if deepest else 0.0
    downside = downside_deviation(returns, monthly_risk_free)
    excess = mean(returns) - monthly_risk_free
    metrics = {
        "start": months[0],
        "end": months[-1],
        "monthly_returns": len(returns),
        "risk_free_rate_annual": rate,
        "total_return": values[-1] / values[0] - 1,
        "cagr": cagr,
        "annual_volatility": std * math.sqrt(12) if std is not None else None,
        "sharpe": excess / std * math.sqrt(12)
        if std is not None and std > 1e-15 else None,
        "sortino": excess * 12 / (downside * math.sqrt(12))
        if downside is not None and downside > 1e-15 else None,
        "calmar": cagr / -max_drawdown if max_drawdown < -1e-15 else None,
        "max_drawdown": max_drawdown,
    }
    for name, event in (("deepest", deepest), ("longest", longest)):
        fields = event.fields() if event else dict.fromkeys(EVENT_FIELDS)
        metrics.update({f"{name}_{key}": value for key, value in fields.items()})
    return metrics, events


def overlap(market: MarketData, asset: str) -> tuple[dict, list[dict]]:
    benchmark = BENCHMARKS[asset]
    actual = market.inputs[benchmark]
    proxy = market.proxies[asset]
    matched = [m for m in market.months if m in proxy and m in actual]
    record = {"asset": asset, "benchmark": benchmark, "start": None, "end": None,
              "paired_months": len(matched), "monthly_returns": 0, "skipped_months": None,
              "monthly_correlation": None, "annual_tracking_error": None,
              "proxy_total_return": None, "actual_total_return": None, "total_return_gap": None,
              "proxy_max_drawdown": None, "actual_max_drawdown": None}
    if not matched:
        return record, []

    first, last = matched[0], matched[-1]
    proxy_navs = [BASE * (proxy[m] / proxy[first]) for m in matched]
    actual_navs = [BASE * (actual[m].value / actual[first].value) for m in matched]
    rows = []
    proxy_returns = []
    actual_returns = []
    errors = []

    previous_month = None
    matched_set = set(matched)
    for month in market.months:
        if not first <= month <= last:
            continue
        p = proxy.get(month)
        a = actual.get(month)
        both = month in matched_set
        row = {
            "month_end": month, "actual_observation_date": a.observed if a else None,
            "proxy_level": p, "actual_level": a.value if a else None,
            "proxy_nav": BASE * (p / proxy[first]) if p is not None else None,
            "actual_nav": BASE * (a.value / actual[first].value) if a else None,
            "matched": both, "proxy_monthly_return": None, "actual_monthly_return": None,
            "monthly_return_error": None, "nav_gap": None,
        }
        if both:
            row["nav_gap"] = row["proxy_nav"] - row["actual_nav"]
            if previous_month and months_between(previous_month, month) == 1:
                pr = p / proxy[previous_month] - 1
                ar = a.value / actual[previous_month].value - 1
                row.update(proxy_monthly_return=pr, actual_monthly_return=ar, monthly_return_error=pr - ar)
                proxy_returns.append(pr)
                actual_returns.append(ar)
                errors.append(pr - ar)
            previous_month = month
        rows.append(row)

    std_error = sample_std(errors)
    corr = None
    if len(errors) >= 2 and stdev(proxy_returns) > 1e-15 and stdev(actual_returns) > 1e-15:
        try:
            corr = correlation(proxy_returns, actual_returns)
        except StatisticsError:
            corr = None
    record.update(
        start=first, end=last, monthly_returns=len(errors), skipped_months=len(rows) - len(matched),
        monthly_correlation=corr,
        annual_tracking_error=std_error * math.sqrt(12) if std_error is not None else None,
        proxy_total_return=proxy_navs[-1] / BASE - 1,
        actual_total_return=actual_navs[-1] / BASE - 1,
        total_return_gap=(proxy_navs[-1] - actual_navs[-1]) / BASE,
        proxy_max_drawdown=min((e.depth for e in drawdowns(matched, proxy_navs)), default=0.0),
        actual_max_drawdown=min((e.depth for e in drawdowns(matched, actual_navs)), default=0.0),
    )
    return record, rows
