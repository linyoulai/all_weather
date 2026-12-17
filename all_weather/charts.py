"""Static plots for cumulative NAV, source coverage and proxy overlaps."""

from datetime import date

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, PercentFormatter

from .calendar import next_month_end, prior_month_end
from .model import HANDOFFS

NAMES = {
    "monthly": "Monthly", "quarterly": "Quarterly", "annual": "Annual", "buy_hold": "Buy and hold",
    "bond": "CDB bonds", "ndx": "Nasdaq-100 in CNY", "gold": "Gold", "metals": "Base metals",
}
COLORS = ("#177266", "#426BA5", "#AC642C", "#784C78")
ACTUAL = "#C1DDDA"
PROXY = "#D7CBEB"
GAP = "#BC8135"


def axes_style(axes):
    for axis in axes:
        axis.spines[["top", "right"]].set_visible(False)
        axis.spines[["left", "bottom"]].set_color("#A6AEB6")
        axis.tick_params(colors="#334155", labelsize=9)
        axis.grid(axis="y", alpha=0.18, color="#586677")
        axis.set_axisbelow(True)


def year_axis(axis):
    locator = mdates.AutoDateLocator(minticks=4, maxticks=12)
    axis.xaxis.set_major_locator(locator)
    axis.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))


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
            if first <= switch <= last:
                axis.vlines(switch, lane - 0.32, lane + 0.32, color="#415C62", linewidth=1)
                axis.annotate(f"{name}  {switch:%Y-%m}", (switch, lane), xytext=(-5, 0),
                              textcoords="offset points", ha="right", va="center", fontsize=8,
                              color="#233348")
    axis.set_yticks(range(len(HANDOFFS)), [NAMES[key] for key in HANDOFFS])
    axis.invert_yaxis()
    axis.set_xlim(first, last)
    axis.set_title("Data sources  ·  Purple: backfill  ·  Green: observed  ·  Amber: proxy patch",
                   loc="left", fontsize=10, color="#334155")
    axis.grid(False)


def cumulative(path, market, series, synthetic):
    figure, (portfolio, assets, source) = plt.subplots(
        3, 1, figsize=(13, 9), sharex=True, layout="constrained",
        gridspec_kw={"height_ratios": (2, 2, 0.82)},
    )
    title = "Four-asset portfolio in CNY"
    figure.suptitle(title + ("  ·  SYNTHETIC DEMO" if synthetic else ""),
                    x=0.05, ha="left", fontsize=18, weight="bold", color="#162736")
    axes_style((portfolio, assets, source))
    for axis, keys, label in (
        (portfolio, ("monthly", "quarterly", "annual", "buy_hold"), "PORTFOLIO STRATEGIES"),
        (assets, ("bond", "ndx", "gold", "metals"), "UNDERLYING ASSETS"),
    ):
        for key, color in zip(keys, COLORS):
            style = "--" if key == "buy_hold" else "-"
            axis.plot(market.months, series[key], label=NAMES[key], color=color,
                      lw=1.7, ls=style)
        axis.set_yscale("log")
        axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))
        axis.set_ylabel("NAV  ·  log scale")
        axis.set_title(label, loc="left", fontsize=10, weight="bold", color="#334155")
        axis.legend(loc="upper left", ncols=2, frameon=False, fontsize=9)
    source_bands(source, market)
    year_axis(source)
    figure.savefig(path, dpi=150)
    plt.close(figure)


def validation(path, summary, rows, synthetic):
    figure, (nav, error) = plt.subplots(2, 1, figsize=(11, 6), sharex=True,
                                       layout="constrained", gridspec_kw={"height_ratios": (2, 1)})
    label = NAMES[summary["asset"]]
    figure.suptitle(f"{label} proxy vs {summary['benchmark'].upper()}"
                    + ("  ·  SYNTHETIC DEMO" if synthetic else ""),
                    x=0.05, ha="left", fontsize=16, weight="bold", color="#162736")
    axes_style((nav, error))
    if rows:
        months = [row["month_end"] for row in rows]
        nav.plot(months, [row["proxy_nav"] for row in rows], label="Independent proxy", color=COLORS[0])
        nav.plot(months, [row["actual_nav"] for row in rows], label="Benchmark observations",
                 color=COLORS[1], marker=".", markersize=2.5)
        nav.legend(loc="upper left", frameon=False)
        nav.set_title(f"{summary['start']:%Y-%m} to {summary['end']:%Y-%m}  ·  "
                      f"{summary['paired_months']} paired levels  ·  "
                      f"{summary['monthly_returns']} paired monthly returns",
                      loc="left", fontsize=10, color="#334155")
        errors = [(m, row["monthly_return_error"]) for m, row in zip(months, rows)
                  if row["monthly_return_error"] is not None]
        if errors:
            x, y = zip(*errors)
            error.bar(x, y, width=20, color=COLORS[2], alpha=0.8)
        for axis in (nav, error):
            axis.set_xlim(prior_month_end(months[0]), next_month_end(months[-1]))
        year_axis(error)
    else:
        nav.text(0.5, 0.5, "No overlapping observations", transform=nav.transAxes,
                 ha="center", va="center", color="#334155")
        error.set_xticks([])
    nav.set_ylabel("NAV  ·  start = 100")
    error.set_ylabel("Return difference")
    error.axhline(0, color="#708093", linewidth=0.75)
    error.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
    figure.savefig(path, dpi=150)
    plt.close(figure)
