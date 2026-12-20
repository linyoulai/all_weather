"""Human-readable and machine-readable backtest deliverables."""

from __future__ import annotations

from datetime import date
from itertools import chain
from pathlib import Path

from .analysis import (
    BASE, BENCHMARKS, EVENT_FIELDS, STRATEGIES, PortfolioPoint, backtest, overlap, performance, relative_returns,
)
from .data import COMMODITIES, Snapshot, staged_directory, write_csv, write_json
from .model import (
    BOND_BRIDGE, BOND_TARGET, BOND_TERMS, GOLD_SWITCH, GRAMS_PER_TROY_OUNCE, HANDOFFS,
    METAL_SWITCH, METAL_WEIGHTS, TARGET_WEIGHTS, MarketData, monthly_market,
)

LABELS = {**{key: strategy.label for key, strategy in STRATEGIES.items()},
          "bond": "国开债", "ndx": "纳指 100（人民币）",
          "gold": "黄金", "metals": "有色金属"}

VALIDATION_FIELDS = (
    "month_end", "actual_observation_date", "proxy_level", "actual_level", "proxy_nav",
    "actual_nav", "matched", "proxy_monthly_return", "actual_monthly_return",
    "monthly_return_error", "nav_gap",
)


def monthly_rows(market: MarketData, portfolios: dict[str, list[PortfolioPoint]], navs: dict):
    asset_returns = {key: [None, *relative_returns(navs[key])] for key in TARGET_WEIGHTS}
    for i, month in enumerate(market.months):
        row = {"month_end": month}
        for key in ("ndx", "fx", "deposit", *COMMODITIES):
            point = market.inputs[key].get(month)
            row[f"input_{key}"] = point.value if point else None
            row[f"input_{key}_observation_date"] = point.observed if point else None
        for key in TARGET_WEIGHTS:
            p = market.assets[key][month]
            row.update({
                f"{key}_level_cny": p.level_cny, f"{key}_nav": navs[key][i],
                f"{key}_monthly_return": asset_returns[key][i], f"{key}_source": p.source,
                f"{key}_source_value": p.source_value, f"{key}_scale_factor": p.scale_factor,
                f"{key}_observation_date": p.observation_date, f"{key}_anchor_date": p.anchor_date,
                f"{key}_is_proxy": p.is_proxy, f"{key}_is_gap_fill": p.is_gap_fill,
            })
            if key in market.proxies:
                row[f"{key}_independent_proxy"] = market.proxies[key].get(month)
        for key, points in portfolios.items():
            p = points[i]
            row[f"{key}_nav"] = p.nav
            row[f"{key}_monthly_return"] = p.monthly_return
            row[f"{key}_rebalanced"] = p.rebalanced
            for asset in TARGET_WEIGHTS:
                row[f"{key}_end_weight_{asset}"] = p.ending_weights.get(asset, 0.0)
        yield row


def handoff_rows(market: MarketData):
    if market.proxy_only:
        return
    for month, asset, left, right in (
        (BOND_BRIDGE, "bond", "deposit_proxy", "cba02551"),
        (GOLD_SWITCH, "gold", "gold_proxy", "au9999"),
        (METAL_SWITCH, "metals", "metals_proxy", "imci"),
        (BOND_TARGET, "bond", "cba02551", "cba05201"),
    ):
        if month > market.months[-1]:
            continue
        former = market.inputs[left][month].value if left == "cba02551" else market.proxies[asset][month]
        observed = market.inputs[right][month]
        yield {"month_end": month, "asset": asset, "former_source": left, "new_source": right,
               "former_level": former, "new_level": observed.value, "new_observation_date": observed.observed,
               "local_scale_factor": observed.value / former,
               "final_stitched_level": market.assets[asset][month].level_cny}


def number(value, *, as_percent=False):
    if value is None:
        return "—"
    return f"{value:.2%}" if as_percent else f"{value:.3f}"


def event_description(row, name):
    if row[f"{name}_peak"] is None:
        return "—"
    peak = row[f"{name}_peak"]
    trough = row[f"{name}_trough"]
    recovery = row[f"{name}_recovery"]
    elapsed = row[f"{name}_peak_to_through_months"]
    from_trough = row[f"{name}_trough_to_through_months"]
    depth = number(row[f"{name}_depth"], as_percent=True)
    if recovery:
        return f"{peak:%Y-%m} → {trough:%Y-%m} → {recovery:%Y-%m}，{depth}，{elapsed} / {from_trough} 月"
    return f"{peak:%Y-%m} → {trough:%Y-%m}，{depth}，尚未修复，已过 {elapsed} / {from_trough} 月"


def markdown_report(path: Path, snapshot: Snapshot, market: MarketData, performance_rows: list[dict],
                    validation_rows: list[dict], rate: float) -> None:
    title = "合成数据演示报告" if snapshot.kind == "synthetic" else "四资产组合历史回测"
    if market.proxy_only:
        title = "四资产组合历史回测（全期代理口径）"
    first, last = market.months[0], market.months[-1]
    lines = [f"# {title}", ""]
    labels = LABELS.copy()
    if snapshot.kind == "historical":
        labels.update({key: f"{LABELS[key]}代理" for key in market.proxy_only_assets})
    if snapshot.kind == "synthetic":
        lines.extend(["**这是合成数据演示。各标的的收益和回撤均由模拟行情计算。**", ""])
    elif market.proxy_only:
        lines.extend([
            "**全期代理口径。纳指 100 和美元兑人民币使用实际观测。国开债、黄金和有色金属全期使用"
            "由实际存款基准利率和商品月均价计算的代理。**",
            "",
            "原定的 CBA02551、CBA05201、Au99.99 和 IMCI 交接仍待相应行情档案。"
            "黄金和有色代理对应国际现货，债券代理延用 2012 年 7 月的五年期基准利率 4.75%。",
            "",
        ])
    elif last < BOND_BRIDGE:
        lines.extend([
            "本期覆盖首次国内基准交接前的区间。纳指 100 和汇率来自历史观测，"
            "国开债、黄金和有色金属使用需求约定的历史代理，输入为实际存款基准利率和商品月均价。",
            "",
        ])
    lines.extend([
        f"区间为 {first:%Y-%m} 至 {last:%Y-%m}，共 {len(market.months)} 个月末。"
        f"初始净值为 100，交易成本为零，年化无风险利率为 {rate:.2%}。", "",
        "纳指 100 / 国开债 50/50 策略按 50% 人民币纳指 100 和 50% 国开债建仓，每年 12 月末恢复目标权重。", "",
        "[四个标的与两种年末再平衡净值图](nav.png) · [完整净值图](nav_all.png) · "
        "[逐月结果](monthly.csv) · [来源交接](handoffs.csv) · "
        "[绩效明细](performance.csv) · [所有水下期](drawdowns.csv) · [运行参数和快照指纹](run.json)", "",
        "## 收益与风险", "",
        "| 标的或策略 | 总收益 | 年化收益 | 年化波动 | 夏普率 | 卡玛率 | 索提诺率 | 最大回撤 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in performance_rows:
        percents = [number(row[key], as_percent=True)
                    for key in ("total_return", "cagr", "annual_volatility", "max_drawdown")]
        lines.append(f"| {labels[row['series']]} | {percents[0]} | {percents[1]} | {percents[2]} "
                     f"| {number(row['sharpe'])} | {number(row['calmar'])} | {number(row['sortino'])} "
                     f"| {percents[3]} |")
    lines.extend([
        "", "## 回撤修复", "",
        "日期依次为前高、谷底、首次恢复前高的月份。月数依次从前高和谷底计至修复月，"
        "尚未修复的事件计至样本末月。", "",
        "| 标的或策略 | 最大回撤事件 | 最长水下期 |",
        "| --- | --- | --- |",
    ])
    for row in performance_rows:
        deepest = event_description(row, "deepest")
        longest = event_description(row, "longest")
        lines.append(f"| {labels[row['series']]} | {deepest} | {longest} |")
    lines.extend([
        "", "## 代理对照", "",
        "[对照汇总 CSV](validation/summary.csv)。累计收益和最大回撤使用共同观测月。"
        "收益相关性和跟踪误差只使用两个月末均成对的单月收益，跳过档案断点。", "",
    ])
    if not any(row["paired_months"] for row in validation_rows):
        lines.extend(["本期的三个代理序列与各自基准均无成对观测。", ""])
    lines.extend([
        "| 代理 | 对照区间 | 配对月末 / 月收益 | 相关性 | 年化跟踪误差 | 代理 / 基准累计收益 | 代理 / 基准最大回撤 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in validation_rows:
        key = row["asset"]
        start, end = row["start"], row["end"]
        bounds = f"{start:%Y-%m} 至 {end:%Y-%m}" if start and end else "—"
        totals = " / ".join(number(row[f"{side}_total_return"], as_percent=True) for side in ("proxy", "actual"))
        drawdowns = " / ".join(number(row[f"{side}_max_drawdown"], as_percent=True) for side in ("proxy", "actual"))
        lines.append(f"| {LABELS[key]} [图](validation/{key}.png) [CSV](validation/{key}.csv) "
                     f"| {bounds} | {row['paired_months']} / {row['monthly_returns']} "
                     f"| {number(row['monthly_correlation'])} "
                     f"| {number(row['annual_tracking_error'], as_percent=True)} | {totals} | {drawdowns} |")
    lines.extend([
        "", "## 历史结果的解读口径", "",
        f"四资产策略中国开债初始权重为 55%。{'全期' if market.proxy_only else '2002 年 1 月前'}使用存款基准利率模拟债券，利率调整时点与"
        "市场债券收益率的变化可能错位，利率不变的月份也会缺少市场波动。"
        f"{'组合' if market.proxy_only else '早期组合'}的回撤深度、谷底月份和修复时长均对这些假设敏感。"
        "中国人民银行 2014 年 11 月起停止公布五年期基准利率，模型延用最后一次公布的五年期利率。"
        "纳指 100 采用价格指数。有色代理采用固定权重的国际现货价格，缺少期货换月损益与逐期持仓变化。", "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8")


def generate(snapshot: Snapshot, cutoff: date, requested: str | None, annual_rate: float,
             destination: Path, *, proxy_only: bool = False) -> MarketData:
    from .charts import cumulative, validation

    market = monthly_market(snapshot, cutoff, proxy_only=proxy_only)
    portfolios = backtest(market)
    navs = {key: [p.nav for p in points] for key, points in portfolios.items()}
    for key, points in market.assets.items():
        first = points[market.months[0]].level_cny
        navs[key] = [BASE * (points[month].level_cny / first) for month in market.months]

    stats, events = [], []
    for key, values in navs.items():
        metrics, drawdowns = performance(market.months, values, annual_rate)
        data_kind = "historical_proxy" if market.proxy_only else snapshot.kind
        stats.append({"series": key, "data_kind": data_kind, **metrics})
        events.extend({"series": key, **event.fields()} for event in drawdowns)

    with staged_directory(destination) as work:
        rows = monthly_rows(market, portfolios, navs)
        first_row = next(rows)
        write_csv(work / "monthly.csv", first_row, chain((first_row,), rows))
        write_csv(work / "performance.csv", stats[0].keys(), stats)
        write_csv(work / "drawdowns.csv", ("series", *EVENT_FIELDS), events)
        write_csv(work / "handoffs.csv", (
            "month_end", "asset", "former_source", "new_source", "former_level", "new_level",
            "new_observation_date", "local_scale_factor", "final_stitched_level",
        ), handoff_rows(market))
        synthetic = snapshot.kind == "synthetic"
        cumulative(work / "nav.png", market, navs, synthetic)
        cumulative(work / "nav_all.png", market, navs, synthetic, include_all=True)
        checks = []
        (work / "validation").mkdir()
        for key in BENCHMARKS:
            summary, detail = overlap(market, key)
            checks.append(summary)
            write_csv(work / "validation" / f"{key}.csv", VALIDATION_FIELDS, detail)
            validation(work / "validation" / f"{key}.png", summary, detail, synthetic)
        write_csv(work / "validation" / "summary.csv", checks[0].keys(), checks)
        write_json(work / "run.json", {
            "start": str(market.months[0]), "end": str(market.months[-1]),
            "requested_cutoff": requested, "complete_month_limit": str(cutoff),
            "month_ends": len(market.months), "risk_free_rate_annual": annual_rate,
            "transaction_cost": 0, "base_nav": BASE, "target_weights": TARGET_WEIGHTS,
            "strategies": {
                key: {"target_weights": strategy.target_weights,
                      "rebalance_months": sorted(strategy.rebalance_months)}
                for key, strategy in STRATEGIES.items()
            },
            "proxy_metal_weights": METAL_WEIGHTS, "proxy_bond_terms": BOND_TERMS,
            "grams_per_troy_ounce": GRAMS_PER_TROY_OUNCE,
            "handoffs": {} if market.proxy_only else {
                key: {str(month): name for month, name in values} for key, values in HANDOFFS.items()
            },
            **({"benchmark_mode": "proxy_only"} if market.proxy_only else {}),
            "snapshot_kind": snapshot.kind, "snapshot_sha256": snapshot.sha256,
            "snapshot_sources": snapshot.sources,
        })
        markdown_report(work / "report.md", snapshot, market, stats, checks, annual_rate)
    return market
