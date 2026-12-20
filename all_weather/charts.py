"""Static plots for cumulative NAV, source coverage and proxy overlaps."""

from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.font_manager as fonts
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, PercentFormatter

from .analysis import STRATEGIES
from .calendar import next_month_end, prior_month_end
from .model import HANDOFFS

NAMES = {
    "bond": "国开债", "ndx": "纳指 100（人民币）", "gold": "黄金", "metals": "有色金属",
}
PROXY_LABELS = {**NAMES, **{key: f"{NAMES[key]}代理" for key in HANDOFFS}}
NAV_LABELS = {
    **{key: strategy.label for key, strategy in STRATEGIES.items()},
    **NAMES, "bond": "国开债（CBA05201）", "gold": "黄金（Au99.99）", "metals": "有色金属（IMCI）",
    "annual_ndx_bond": "纳指 / 国开债 50/50",
}
COLORS = {
    "monthly": "#D1495B", "quarterly": "#E07B39", "annual": "#25263D", "buy_hold": "#6A4C93",
    "annual_ndx_bond": "#007E8A",
    "bond": "#177266", "ndx": "#426BA5", "gold": "#AC642C", "metals": "#784C78",
}
ACTUAL = "#C1DDDA"
PROXY = "#D7CBEB"
GAP = "#BC8135"
ASSETS = ("bond", "ndx", "gold", "metals")

CHINESE_FONT = Path(__file__).with_name("fonts") / "DroidSansFallbackSubset.ttf"
fonts.fontManager.addfont(CHINESE_FONT)
CHART_STYLE = {
    "font.family": [fonts.FontProperties(fname=CHINESE_FONT).get_name(), "DejaVu Sans"],
}


def axes_style(axes):
    for axis in axes:
        axis.spines[["top", "right"]].set_visible(False)
        axis.spines[["left", "bottom"]].set_color("#A6AEB6")
        axis.tick_params(colors="#334155", labelsize=9)
        axis.grid(axis="y", alpha=0.18, color="#586677")
        axis.set_axisbelow(True)


def year_axis(axis, endpoints=None):
    if endpoints:
        first, last = endpoints
        ticks = [date(year, 1, 1) for year in range((first.year // 5 + 1) * 5, last.year, 5)]
        final_label_space = (last - first) * 0.06
        middle = [day for day in ticks if last - day >= final_label_space]
        dates = [first, *middle, last]
        labels = [f"{first:%Y年%m月}", *(f"{day:%Y年}" for day in middle), f"{last:%Y年%m月}"]
        axis.set_xticks(dates, labels)
        return
    axis.xaxis.set_major_locator(mdates.YearLocator(5, month=1, day=1))
    axis.xaxis.set_major_formatter(mdates.DateFormatter("%Y年"))


def contributions_chart(path, days, lump_sums, contributions, asset_returns):
    with plt.rc_context(CHART_STYLE):
        fig, panels = plt.subplots(3, 2, figsize=(13, 9), sharex=True, sharey=True,
                                   layout="constrained")
        axes = list(panels.flat)
        for axis, (key, strategy) in zip(axes, STRATEGIES.items()):
            lump, = axis.plot(days, [(value - 1) * 100 for value in lump_sums[key]],
                              color="#426BA5", linewidth=1.3, label="一次投入")
            dca, = axis.plot(days, [(value - 1) * 100 for value in contributions[key]],
                             color="#AE4C16", linewidth=1.5, label="每日定投")
            axis.set_title(strategy.label, loc="left", color="#233348", fontsize=11)
            axis.set_xlim(days[0], days[-1])
            axis.tick_params(labelbottom=True)
        axis = axes[-1]
        lump, = axis.plot(days, [(value - 1) * 100 for value in asset_returns["ndx"]],
                          color="#426BA5", linewidth=1.3, label="一次买入纳指 100")
        dca, = axis.plot(days, [(value - 1) * 100 for value in contributions["ndx"]],
                         color="#AE4C16", linewidth=1.5, label="每日定投纳指 100")
        axis.set_title("纳指 100", loc="left", color="#233348", fontsize=11)
        axis.set_xlim(days[0], days[-1])
        axis.tick_params(labelbottom=True)
        axes_style(axes[:-1])
        year_axis(axes[0], (days[0], days[-1]))
        axes[0].yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
        axes[0].set_ylabel("累计收益率")
        axis.legend(handles=[lump, dca], loc="best", frameon=False, fontsize=11)
        fig.suptitle("五种策略与纳指 100 累计收益率", fontsize=18, color="#233348")
        fig.savefig(path, dpi=150, facecolor="white")
        plt.close(fig)


@matplotlib.rc_context(CHART_STYLE)
def annual_comparison(path, days, lump_sums, contributions):
    fig, axis = plt.subplots(figsize=(13, 7), layout="constrained")
    annual_labels = {"annual": "四资产年末再平衡", "annual_ndx_bond": NAV_LABELS["annual_ndx_bond"]}
    for key in ASSETS:
        axis.plot(days, lump_sums[key], color=COLORS[key], linewidth=1.15, label=PROXY_LABELS[key])
    for key, label in annual_labels.items():
        axis.plot(days, lump_sums[key], color=COLORS[key], linewidth=1.65, label=f"{label}（一次投入）")

    axes_style([axis])
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value - 1:,.0%}"))
    axis.set_ylabel("累计收益率", color="#334155")
    axis.set_xlim(days[0], days[-1])
    year_axis(axis, (days[0], days[-1]))
    fig.suptitle("四个标的与两种年末再平衡策略", fontsize=18, color="#233348")
    fig.legend(loc="outside lower center", ncols=2, frameon=False, fontsize=10, handlelength=3)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)


def source_bands(axis, market):
    first, last = market.months[0], market.months[-1]
    for lane, key in enumerate(HANDOFFS):
        points = market.assets[key]
        segments = []
        current = None
        for month in market.months:
            point = points[month]
            color = GAP if point.is_gap_fill else PROXY if point.is_proxy else ACTUAL
            if color != current:
                segments.append((month, color))
                current = color
        for i, (start, color) in enumerate(segments):
            stop = segments[i + 1][0] if i + 1 < len(segments) else next_month_end(last)
            axis.barh(lane, stop - start, left=start, height=0.55, color=color, linewidth=0)
        for switch, name in HANDOFFS[key]:
            if not market.proxy_only and first <= switch <= last:
                axis.vlines(switch, lane - 0.32, lane + 0.32, color="#415C62", linewidth=1)
                axis.annotate(f"{name}  {switch:%Y年%m月}", (switch, lane), xytext=(-5, 0),
                              textcoords="offset points", ha="right", va="center", fontsize=8,
                              color="#233348")
    axis.set_yticks(range(len(HANDOFFS)), [NAMES[key] for key in HANDOFFS])
    axis.invert_yaxis()
    axis.set_xlim(first, last)
    axis.set_title("数据来源  ·  紫色为历史代理  ·  绿色为基准观测  ·  橙色为缺月补值",
                   loc="left", fontsize=10, color="#334155")
    axis.grid(False)


def nav_panel(axis, months, series, keys, labels):
    for key in keys:
        axis.plot(months, series[key], label=labels[key], color=COLORS[key],
                  linewidth=2.0, linestyle="--" if key == "buy_hold" else "-")
    end_labels(axis, months, series, keys, labels)
    axis.set_ylabel("累计净值（人民币）")
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))
    axis.legend(loc="upper left", ncols=2, frameon=False, fontsize=8, handlelength=2.2)


def end_labels(axis, months, series, keys, labels):
    last = months[-1]
    ymin, ymax = axis.get_ylim()
    gap = (ymax - ymin) * 0.035
    endpoints = sorted((series[key][-1], key) for key in keys)
    positions = []
    for value, _ in endpoints:
        positions.append(max(value, positions[-1] + gap) if positions else value)
    overflow = max(0, positions[-1] - (ymax - gap / 2))
    text_x = last + (last - months[0]) * 0.026
    for (value, key), y in zip(endpoints, positions):
        axis.annotate(labels[key], xy=(last, value), xytext=(text_x, y - overflow),
                      ha="left", va="center", fontsize=8, color=COLORS[key],
                      arrowprops={"arrowstyle": "-", "color": COLORS[key], "lw": 0.7, "alpha": 0.55})


@matplotlib.rc_context(CHART_STYLE)
def cumulative(path, market, series, synthetic, *, include_all=False):
    if include_all:
        keys = (*STRATEGIES, *ASSETS)
        title = "四资产组合与标的净值"
    else:
        keys = ("annual", "annual_ndx_bond", *ASSETS)
        title = "四个标的与年末再平衡组合净值"
    figure, axes = plt.subplots(
        2, 1, figsize=(13, 7.6), sharex=False, layout="constrained",
        gridspec_kw={"height_ratios": [2.4, 0.6]},
    )
    suffix = "  ·  合成数据演示" if synthetic else "  ·  历史代理" if market.proxy_only else ""
    figure.suptitle(title + suffix,
                    x=0.05, ha="left", fontsize=18, weight="bold", color="#162736")
    axes_style(axes)
    labels = NAV_LABELS.copy()
    if not synthetic:
        labels.update({key: f"{NAMES[key]}代理" for key in market.proxy_only_assets})
    nav_panel(axes[0], market.months, series, keys, labels)
    axes[0].set_title("人民币计价，起点为 100", loc="left", fontsize=10, color="#334155")
    axes[0].margins(x=0)
    span = market.months[-1] - market.months[0]
    axes[0].set_xlim(market.months[0], market.months[-1] + span * 0.14)
    endpoints = (market.months[0], market.months[-1]) if market.proxy_only else None
    year_axis(axes[0], endpoints)
    source_bands(axes[1], market)
    axes[1].set_xlim(axes[0].get_xlim())
    year_axis(axes[1], endpoints)
    figure.savefig(path, dpi=150)
    plt.close(figure)


@matplotlib.rc_context(CHART_STYLE)
def validation(path, summary, rows, synthetic):
    figure, (nav, error) = plt.subplots(2, 1, figsize=(11, 6), sharex=True,
                                       layout="constrained", gridspec_kw={"height_ratios": (2, 1)})
    label = NAMES[summary["asset"]]
    benchmark = HANDOFFS[summary["asset"]][-1][1]
    figure.suptitle(f"{label}代理与基准对照（{benchmark}）"
                    + ("  ·  合成数据演示" if synthetic else ""),
                    x=0.05, ha="left", fontsize=16, weight="bold", color="#162736")
    axes_style((nav, error))
    if rows:
        months = [row["month_end"] for row in rows]
        nav.plot(months, [row["proxy_nav"] for row in rows], label="独立代理", color=COLORS["bond"])
        nav.plot(months, [row["actual_nav"] for row in rows], label="基准观测",
                 color=COLORS["ndx"], marker=".", markersize=2.5)
        nav.legend(loc="upper left", frameon=False)
        nav.set_title(f"{summary['start']:%Y年%m月}至{summary['end']:%Y年%m月}  ·  "
                      f"{summary['paired_months']} 个配对月末  ·  "
                      f"{summary['monthly_returns']} 个配对月收益",
                      loc="left", fontsize=10, color="#334155")
        errors = [(m, row["monthly_return_error"]) for m, row in zip(months, rows)
                  if row["monthly_return_error"] is not None]
        if errors:
            x, y = zip(*errors)
            error.bar(x, y, width=20, color=COLORS["gold"], alpha=0.8)
        for axis in (nav, error):
            axis.set_xlim(prior_month_end(months[0]), next_month_end(months[-1]))
        year_axis(error)
    else:
        nav.text(0.5, 0.5, "暂无重叠观测", transform=nav.transAxes,
                 ha="center", va="center", color="#334155")
        error.set_xticks([])
    nav.set_ylabel("累计净值（起点为 100）")
    error.set_ylabel("月收益差")
    error.axhline(0, color="#708093", linewidth=0.75)
    error.yaxis.set_major_formatter(PercentFormatter(xmax=1))
    figure.savefig(path, dpi=150)
    plt.close(figure)
