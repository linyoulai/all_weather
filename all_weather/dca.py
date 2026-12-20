"""Fixed-contribution backtest on the Nasdaq trading calendar."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from itertools import chain
from pathlib import Path

from .analysis import BASE, STRATEGIES, PortfolioPoint, performance, portfolio_paths
from .calendar import month_end, prior_month_end
from .charts import PROXY_LABELS, annual_comparison, contributions_chart
from .data import (DataError, Observation, Snapshot, checked, file_hash, fred_csv,
                   monthly, staged_directory, write_csv, write_json)
from .model import AssetPoint, monthly_market
from .report import number

START = date(1986, 1, 2)
DEFAULT_CONTRIBUTION = 100.0
NDX_SOURCE = "https://fred.stlouisfed.org/series/NASDAQ100"
FX_SOURCE = "https://fred.stlouisfed.org/series/DEXCHUS"
MONTHLY_METRICS = ("cagr", "annual_volatility", "sharpe", "calmar", "sortino", "max_drawdown")
PERFORMANCE_NOTE = (
    "年化收益、波动、夏普率、卡玛率、索提诺率和最大回撤按一次投入的首日及月末净值计算。"
    "年化无风险利率和交易成本均为零。"
)


@dataclass(frozen=True)
class DailyMarket:
    days: list[date]
    assets: dict[str, dict[date, AssetPoint]]
    month_closes: set[date]
    proxy_month: dict[date, date]
    fx: dict[date, Observation]


@dataclass(frozen=True)
class ContributionPoint:
    units: float
    cost: float
    value: float

    @property
    def total_return(self) -> float:
        return (self.value - self.cost) / self.cost


def daily_market(snapshot: Snapshot, ndx: list[Observation], cutoff: date) -> DailyMarket:
    market = monthly_market(snapshot, cutoff, proxy_only=True)
    quotes = [point for point in ndx if START <= point.day <= market.months[-1]]
    if len(quotes) < 2 or quotes[0].day != START:
        raise DataError(f"NASDAQ100: daily coverage must start on {START} and include multiple closes")

    closes = monthly(quotes)
    for month in market.months:
        if month >= START:
            actual = closes.get(month)
            expected = market.inputs["ndx"][month]
            if (actual is None or actual.day != expected.observed
                    or not math.isclose(actual.value, expected.value, rel_tol=0, abs_tol=1e-8)):
                raise DataError(f"NASDAQ100: daily export does not match the snapshot close for {month:%Y-%m}")
    rebalance_dates = {point.day: month for month, point in closes.items()}
    fx_quotes = snapshot.series["fx"]
    if any(point.day != point.observed for point in fx_quotes):
        raise DataError("DEXCHUS: use FX rows dated on their actual observation days")
    fx_stream = iter(fx_quotes)
    next_fx = next(fx_stream, None)
    fx = None
    proxy_month = prior_month_end(START)
    proxy_dates = {}
    fx_by_day = {}
    assets = {key: {} for key in market.assets}

    for quote in quotes:
        day = quote.day
        while next_fx and next_fx.day <= day:
            fx = next_fx
            next_fx = next(fx_stream, None)
        if fx is None:
            raise DataError(f"DEXCHUS: no exchange rate on or before {day}")
        fx_by_day[day] = fx
        proxy_month = rebalance_dates.get(day, proxy_month)
        proxy_dates[day] = proxy_month
        assets["ndx"][day] = AssetPoint(quote.value * fx.value, "ndx", day, quote.value, fx.value)
        assets["bond"][day] = market.assets["bond"][proxy_month]
        # Undo the monthly CNY conversion before marking the USD proxies at each day's FX.
        fx_ratio = fx.value / market.inputs["fx"][proxy_month].value
        for key in ("gold", "metals"):
            proxy = market.assets[key][proxy_month]
            assets[key][day] = AssetPoint(proxy.level_cny * fx_ratio, proxy.source)

    return DailyMarket([quote.day for quote in quotes], assets, set(rebalance_dates),
                       proxy_dates, fx_by_day)


def accumulate(navs: Iterable[float], amount: float) -> list[ContributionPoint]:
    if amount <= 0 or not math.isfinite(amount):
        raise DataError("daily contribution must be positive and finite")
    units = 0.0
    rows = []
    for day_number, nav in enumerate(navs, start=1):
        value = units * nav + amount
        units += amount / nav
        cost = amount * day_number
        if not math.isfinite(value) or not math.isfinite(cost):
            raise DataError("daily contribution produces a non-finite account balance")
        rows.append(ContributionPoint(units, cost, value))
    return rows


def daily_rows(market: DailyMarket, paths: dict[str, list[PortfolioPoint]],
               navs: dict[str, list[float]], accounts: dict[str, list[ContributionPoint]],
               amount: float):
    for i, day in enumerate(market.days):
        fx = market.fx[day]
        row = {
            "date": day, "fx_observation_date": fx.observed, "usd_cny": fx.value,
            "proxy_month_end": market.proxy_month[day], "contribution_cny": amount,
            "cumulative_contributions_cny": accounts["monthly"][i].cost,
        }
        for key, points in accounts.items():
            nav, account = navs[key][i], points[i]
            row[f"{key}_nav"] = nav
            if key in paths:
                row[f"{key}_rebalanced"] = paths[key][i].rebalanced
            row.update({
                f"{key}_lump_sum_return": nav / BASE - 1,
                f"{key}_dca_units": account.units, f"{key}_dca_value_cny": account.value,
                f"{key}_dca_return": account.total_return,
            })
        yield row


def performance_table(rows: list[dict]) -> str:
    lines = [
        "| 标的或策略 | 一次投入累计收益 | 定投累计收益 | 定投期末市值（元） | 年化收益 | 年化波动 | "
        "夏普率 | 卡玛率 | 索提诺率 | 最大回撤 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        value = row["dca_value_cny"]
        columns = [
            row["label"], number(row["lump_sum_return"], as_percent=True),
            number(row["dca_return"], as_percent=True), f"{value:,.2f}" if value is not None else "—",
            *(number(row[key], as_percent=key in ("cagr", "annual_volatility", "max_drawdown"))
              for key in MONTHLY_METRICS),
        ]
        lines.append("| " + " | ".join(columns) + " |")
    return "\n".join(lines)


def comparison_rows(market: DailyMarket, lump_sums: dict[str, list[float]],
                    accounts: dict[str, list[ContributionPoint]], amount: float) -> list[dict]:
    days = market.days
    indices = [i for i, day in enumerate(days) if i == 0 or day in market.month_closes]
    months = [days[i] for i in indices]
    labels = {**{key: strategy.label for key, strategy in STRATEGIES.items()}, **PROXY_LABELS}
    rows = []
    for key, values in lump_sums.items():
        metrics, _ = performance(months, [values[i] for i in indices], 0)
        last = accounts[key][-1] if key in accounts else None
        rows.append({
            "strategy": key, "label": labels[key], "start": days[0], "end": days[-1],
            "trading_days": len(days), "daily_contribution_cny": amount if last else None,
            "lump_sum_return": metrics["total_return"],
            "dca_cost_cny": last.cost if last else None,
            "dca_value_cny": last.value if last else None,
            "dca_return": last.total_return if last else None,
            **{metric: metrics[metric] for metric in MONTHLY_METRICS},
        })
    return rows


def generate_dca(snapshot: Snapshot, ndx_file: Path, cutoff: date, destination: Path,
                 amount: float = DEFAULT_CONTRIBUTION) -> DailyMarket:
    ndx_hash = file_hash(ndx_file)
    ndx = checked(fred_csv(ndx_file, "ndx"), "ndx")
    if file_hash(ndx_file) != ndx_hash:
        raise DataError(f"{ndx_file}: input changed while reading")
    market = daily_market(snapshot, ndx, cutoff)
    days = market.days
    paths = portfolio_paths(days, market.assets, market.month_closes)
    navs = {key: [point.nav for point in points] for key, points in paths.items()}
    for key, points in market.assets.items():
        initial = points[days[0]].level_cny
        navs[key] = [BASE * (points[day].level_cny / initial) for day in days]
    accounts = {key: accumulate(navs[key], amount) for key in (*paths, "ndx")}
    lump_sums = {key: [nav / BASE for nav in values] for key, values in navs.items()}
    contributions = {key: [point.value / point.cost for point in points] for key, points in accounts.items()}
    summary = comparison_rows(market, lump_sums, accounts, amount)
    with staged_directory(destination) as output:
        rows = daily_rows(market, paths, navs, accounts, amount)
        first_row = next(rows)
        write_csv(output / "daily.csv", first_row, chain((first_row,), rows))
        write_csv(output / "performance.csv", summary[0], summary)
        write_json(output / "run.json", {
            "start": days[0].isoformat(), "end": days[-1].isoformat(),
            "last_proxy_month": market.proxy_month[days[-1]].isoformat(),
            "trading_days": len(days), "daily_contribution_cny": amount,
            "snapshot_sha256": snapshot.sha256, "ndx_daily_sha256": ndx_hash,
            "ndx_source": NDX_SOURCE, "fx_source": FX_SOURCE,
        })
        contributions_chart(output / "dca.png", days, lump_sums, contributions)
        annual_comparison(output / "nav.png", days, lump_sums, contributions)
        (output / "report.md").write_text(f"""# 五种策略与纳指 100 的每日定投回测

**{days[0]} 至 {days[-1]}**，共 **{len(days):,} 个纳指 100 交易日**。每个交易日按收盘净值投入 **{amount:g} 元人民币**。

## 绩效指标

{performance_table(summary)}

{PERFORMANCE_NOTE}

[逐日收益与持仓 CSV](daily.csv) · [绩效汇总 CSV](performance.csv) · [输入校验和与运行参数](run.json)

## 四个标的与两种年末再平衡策略

![四个标的与两种年末再平衡策略的累计收益率，虚线为每日定投](nav.png)

实线为一次投入。纳指 100 及两种年末再平衡策略的定投以同色虚线表示。纵轴以市值与投入成本的比值为对数刻度，标签显示累计收益率。

## 五种策略的一次投入与每日定投

![一次投入和每日定投累计收益率](dca.png)

## 计算口径

- 一次投入和定投共用同一条策略净值，首日净值为 100。调仓沿用策略设定，在相应月份的最后一个纳指交易日收盘重设权重，次日收益使用新权重。
- 当日买入份额等于固定投入金额除以当日策略净值。期末份额乘以净值得到市值。定投累计收益率为（市值 − 累计投入）÷ 累计投入。两列收益率分别按各自投入成本计算，均为累计值。
- 纳指用实际美元日收盘，美元资产按同日或此前最近一次实际美元兑人民币汇率折算。[FRED 纳指 100]({NDX_SOURCE}) · [FRED 美元兑人民币]({FX_SOURCE})
- 国开债、黄金和有色金属沿用历史回测的代理。首日用 1985 年 12 月的代理估值。国开债人民币估值和两类商品美元估值在每月最后一个纳指交易日更新，月内沿用上一期代理，美元估值仍按日折算。商品月均值按所属月份事后入账，实际发布时间可能在下月。
- 截止日取历史输入共同覆盖的完整月份的最后一个纳指交易日。逐日表的 `proxy_month_end` 和 `fx_observation_date` 标明估值来源日期，收益率列以小数存储。
""", encoding="utf-8")
    return market
