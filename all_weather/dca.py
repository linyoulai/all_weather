"""Fixed-contribution backtest on the Nasdaq trading calendar."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from itertools import chain
from pathlib import Path

from .analysis import BASE, STRATEGIES, PortfolioPoint, portfolio_paths
from .calendar import month_end, prior_month_end
from .charts import contributions_chart
from .data import (DataError, Observation, Snapshot, checked, file_hash, fred_csv,
                   monthly, staged_directory, write_csv, write_json)
from .model import AssetPoint, monthly_market

START = date(1986, 1, 2)
DEFAULT_CONTRIBUTION = 100.0
NDX_SOURCE = "https://fred.stlouisfed.org/series/NASDAQ100"
FX_SOURCE = "https://fred.stlouisfed.org/series/DEXCHUS"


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


def accumulate(points: list[PortfolioPoint], amount: float) -> list[ContributionPoint]:
    if amount <= 0 or not math.isfinite(amount):
        raise DataError("daily contribution must be positive and finite")
    units = 0.0
    rows = []
    for day_number, point in enumerate(points, start=1):
        value = units * point.nav + amount
        units += amount / point.nav
        cost = amount * day_number
        if not math.isfinite(value) or not math.isfinite(cost):
            raise DataError("daily contribution produces a non-finite account balance")
        rows.append(ContributionPoint(units, cost, value))
    return rows


def daily_rows(market: DailyMarket, paths, contributions, amount: float):
    for i, day in enumerate(market.days):
        fx = market.fx[day]
        row = {
            "date": day, "fx_observation_date": fx.observed, "usd_cny": fx.value,
            "proxy_month_end": market.proxy_month[day], "contribution_cny": amount,
            "cumulative_contributions_cny": contributions["monthly"][i].cost,
        }
        for key in STRATEGIES:
            point = paths[key][i]
            account = contributions[key][i]
            row.update({
                f"{key}_nav": point.nav, f"{key}_rebalanced": point.rebalanced,
                f"{key}_lump_sum_return": point.nav / BASE - 1,
                f"{key}_dca_units": account.units, f"{key}_dca_value_cny": account.value,
                f"{key}_dca_return": account.total_return,
            })
        yield row


def performance_table(rows: list[dict]) -> str:
    lines = [
        "| 策略 | 一次投入累计收益率 | 定投累计投入（元） | 定投期末市值（元） | 定投累计收益率 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(f"| {row['label']} | {row['lump_sum_return']:.2%} | "
                     f"{row['dca_cost_cny']:,.2f} | {row['dca_value_cny']:,.2f} | "
                     f"{row['dca_return']:.2%} |")
    return "\n".join(lines)


def generate_dca(snapshot: Snapshot, ndx_file: Path, cutoff: date, destination: Path,
                 amount: float = DEFAULT_CONTRIBUTION) -> DailyMarket:
    ndx_hash = file_hash(ndx_file)
    ndx = checked(fred_csv(ndx_file, "ndx"), "ndx")
    if file_hash(ndx_file) != ndx_hash:
        raise DataError(f"{ndx_file}: input changed while reading")
    market = daily_market(snapshot, ndx, cutoff)
    days = market.days
    paths = portfolio_paths(days, market.assets, market.month_closes)
    contributions = {key: accumulate(points, amount) for key, points in paths.items()}
    summary = []
    for key, strategy in STRATEGIES.items():
        last = contributions[key][-1]
        summary.append({
            "strategy": key, "label": strategy.label, "start": days[0], "end": days[-1],
            "trading_days": len(days), "daily_contribution_cny": amount,
            "lump_sum_return": paths[key][-1].nav / BASE - 1,
            "dca_cost_cny": last.cost, "dca_value_cny": last.value,
            "dca_return": last.total_return,
        })
    with staged_directory(destination) as output:
        rows = daily_rows(market, paths, contributions, amount)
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
        contributions_chart(
            output / "dca.png", days,
            {key: [point.nav / BASE for point in points] for key, points in paths.items()},
            {key: [point.value / point.cost for point in points] for key, points in contributions.items()},
        )
        (output / "report.md").write_text(f"""# 五种策略的每日定投回测

**{days[0]} 至 {days[-1]}**，共 **{len(days):,} 个纳指 100 交易日**。每个交易日按收盘净值投入 **{amount:g} 元人民币**。

![一次投入和每日定投累计收益率](dca.png)

纵轴按资产市值与投入成本的比值取对数刻度，刻度标签显示累计收益率。

{performance_table(summary)}

[逐日收益与持仓 CSV](daily.csv) · [绩效汇总 CSV](performance.csv) · [输入校验和与运行参数](run.json)

## 计算口径

- 一次投入和定投共用同一条策略净值，首日净值为 100。调仓沿用策略设定，在相应月份的最后一个纳指交易日收盘重设权重，次日收益使用新权重。
- 当日买入份额等于固定投入金额除以当日策略净值。期末份额乘以净值得到市值。定投累计收益率为（市值 − 累计投入）÷ 累计投入。两列收益率分别按各自投入成本计算，均为累计值。交易成本为零。
- 纳指用实际美元日收盘，美元资产按同日或此前最近一次实际美元兑人民币汇率折算。[FRED 纳指 100]({NDX_SOURCE}) · [FRED 美元兑人民币]({FX_SOURCE})
- 国开债、黄金和有色金属沿用历史回测的代理。首日用 1985 年 12 月的代理估值。国开债人民币估值和两类商品美元估值在每月最后一个纳指交易日更新，月内沿用上一期代理，美元估值仍按日折算。商品月均值按所属月份事后入账，实际发布时间可能在下月。
- 截止日取历史输入共同覆盖的完整月份的最后一个纳指交易日。逐日表的 `proxy_month_end` 和 `fx_observation_date` 标明估值来源日期，收益率列以小数存储。
""", encoding="utf-8")
    return market
