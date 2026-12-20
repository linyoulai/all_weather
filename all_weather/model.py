"""Proxy models and the unified monthly asset interface."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from statistics import fmean

from .calendar import month_range
from .data import COMMODITIES, DataError, Observation, Snapshot, monthly

START = date(1985, 1, 31)
BOND_BRIDGE = date(2002, 1, 31)
GOLD_SWITCH = date(2002, 10, 31)
METAL_SWITCH = date(2012, 12, 31)
BOND_TARGET = date(2016, 9, 30)

TARGET_WEIGHTS = {"bond": 0.55, "ndx": 0.30, "gold": 0.075, "metals": 0.075}
METAL_WEIGHTS = {"copper": 0.6630, "aluminum": 0.1306, "lead": 0.0500, "zinc": 0.1564}
BOND_TERMS = (7, 8, 9, 10)
GRAMS_PER_TROY_OUNCE = 31.1034768
PROXY_SOURCES = {
    "deposit_proxy": "Five-year deposit rate bond proxy",
    "gold_proxy": "International gold proxy",
    "metals_proxy": "International metals proxy",
}
HANDOFFS = {
    "bond": ((BOND_BRIDGE, "CBA02551"), (BOND_TARGET, "CBA05201")),
    "gold": ((GOLD_SWITCH, "Au99.99"),),
    "metals": ((METAL_SWITCH, "IMCI"),),
}


@dataclass(frozen=True)
class AssetPoint:
    level_cny: float
    source: str
    observation_date: date | None = None
    source_value: float | None = None
    scale_factor: float = 1.0
    anchor_date: date | None = None
    is_gap_fill: bool = False

    def __post_init__(self) -> None:
        if not math.isfinite(self.level_cny) or self.level_cny <= 0:
            raise DataError(f"{self.source}: calculated level must be positive and finite")

    @property
    def is_proxy(self) -> bool:
        return self.source in PROXY_SOURCES


@dataclass(frozen=True)
class MarketData:
    months: list[date]
    assets: dict[str, dict[date, AssetPoint]]
    proxies: dict[str, dict[date, float]]
    inputs: dict[str, dict[date, Observation]]
    proxy_only: bool = False

    @property
    def proxy_only_assets(self) -> set[str]:
        return {key for key, points in self.assets.items()
                if points and all(point.is_proxy for point in points.values())}


def require_month(points: dict, month: date, label: str):
    try:
        return points[month]
    except KeyError:
        raise DataError(f"{label}: missing data for {month:%Y-%m}") from None


def coverage_end(inputs: dict[str, dict[date, Observation]], upper: date, *, proxy_only: bool = False) -> date:
    def last(key: str, first: date = START) -> date:
        points = inputs.get(key, {})
        final = max(points, default=date.min)
        if final < first:
            raise DataError(f"{key}: no coverage on or after {first:%Y-%m}")
        return final

    bound = min(upper, last("ndx"), last("fx"))
    if proxy_only:
        return min(bound, *(last(key) for key in COMMODITIES))
    if bound >= BOND_TARGET:
        bound = min(bound, last("cba05201", BOND_TARGET))
    elif bound >= BOND_BRIDGE:
        bound = min(bound, last("cba02551", BOND_BRIDGE))
    if bound >= METAL_SWITCH:
        bound = min(bound, last("imci", METAL_SWITCH))
    else:
        bound = min(bound, *(last(key) for key in METAL_WEIGHTS))
    if bound >= GOLD_SWITCH:
        bound = min(bound, last("au9999", GOLD_SWITCH))
    else:
        bound = min(bound, last("gold"))
    return bound


def monthly_deposit(rows: list[Observation], months: list[date]) -> dict[date, Observation]:
    result = {}
    effective = None
    changes = iter(rows)
    pending = next(changes, None)
    for month in months:
        while pending and pending.day <= month:
            effective = pending
            pending = next(changes, None)
        if effective is None:
            raise DataError(f"deposit: no five-year rate effective at {month:%Y-%m}")
        result[month] = effective
    return result


def bond_growth(old_rate: float, new_rate: float) -> float:
    """Average dirty value of four formerly par bonds after one month."""
    return fmean(
        sum((old_rate + (year == term)) / (1 + new_rate) ** (year - 1 / 12)
            for year in range(1, term + 1))
        for term in BOND_TERMS
    )


def bond_proxy(rates: dict[date, Observation]) -> dict[date, float]:
    level = 100.0
    previous = None
    result = {}
    for month, point in rates.items():
        if previous is not None:
            level *= bond_growth(previous, point.value)
        result[month] = level
        previous = point.value
    return result


def gold_proxy(months: list[date], inputs: dict[str, dict[date, Observation]]) -> dict[date, float]:
    return {
        month: inputs["gold"][month].value * inputs["fx"][month].value / GRAMS_PER_TROY_OUNCE
        for month in months if month in inputs["gold"]
    }


def metals_proxy(months: list[date], inputs: dict[str, dict[date, Observation]]) -> dict[date, float]:
    result = {}
    previous = None
    level = 100.0
    joint_end = min(max(inputs[key], default=date.min) for key in METAL_WEIGHTS)
    for month in months:
        if month > joint_end:
            break
        prices = {key: require_month(inputs[key], month, key).value for key in METAL_WEIGHTS}
        fx = inputs["fx"][month].value
        if previous is not None:
            prior_prices, prior_fx = previous
            usd_growth = sum(weight * prices[key] / prior_prices[key]
                             for key, weight in METAL_WEIGHTS.items())
            level *= usd_growth * fx / prior_fx
        result[month] = level
        previous = prices, fx
    return result


def scale_to(series: dict[date, float], months: list[date], label: str,
             switch: date, anchor: Observation | None) -> dict[date, AssetPoint]:
    factor = anchor.value / require_month(series, switch, label) if anchor else 1.0
    result = {}
    for month in months:
        raw = require_month(series, month, label)
        result[month] = AssetPoint(
            raw * factor, label, source_value=raw, scale_factor=factor,
            anchor_date=anchor.observed if anchor else None,
        )
    return result


def quote(point: Observation, key: str) -> AssetPoint:
    return AssetPoint(point.value, key, point.observed, source_value=point.value)


def bond_asset(months: list[date], proxy: dict[date, float],
               inputs: dict[str, dict[date, Observation]]) -> dict[date, AssetPoint]:
    end = months[-1]
    bridge = require_month(inputs["cba02551"], BOND_BRIDGE, "cba02551") if end >= BOND_BRIDGE else None
    target = require_month(inputs["cba05201"], BOND_TARGET, "cba05201") if end >= BOND_TARGET else None
    factor = 1.0
    if target:
        bridge_at_target = require_month(inputs["cba02551"], BOND_TARGET, "cba02551 overlap")
        factor = target.value / bridge_at_target.value

    result = scale_to(proxy, [m for m in months if m < BOND_BRIDGE], "deposit_proxy",
                      BOND_BRIDGE, bridge)
    if target:
        result = {
            m: AssetPoint(p.level_cny * factor, p.source, source_value=p.source_value,
                          scale_factor=p.scale_factor * factor, anchor_date=p.anchor_date)
            for m, p in result.items()
        }
    for month in months:
        if BOND_BRIDGE <= month < BOND_TARGET:
            point = require_month(inputs["cba02551"], month, "cba02551")
            result[month] = AssetPoint(point.value * factor, "cba02551", point.observed,
                                       point.value, factor, target.observed if target else None)
        elif month >= BOND_TARGET:
            result[month] = quote(require_month(inputs["cba05201"], month, "cba05201"), "cba05201")
    return result


def gold_asset(months: list[date], proxy: dict[date, float],
               observed: dict[date, Observation]) -> dict[date, AssetPoint]:
    anchor = require_month(observed, GOLD_SWITCH, "au9999") if months[-1] >= GOLD_SWITCH else None
    result = scale_to(proxy, [m for m in months if m < GOLD_SWITCH], "gold_proxy", GOLD_SWITCH, anchor)
    last_actual = None
    for month in months:
        if month < GOLD_SWITCH:
            continue
        if month in observed:
            last_actual = month
            result[month] = quote(observed[month], "au9999")
        else:
            base = observed[last_actual]
            raw = require_month(proxy, month, "gold_proxy")
            factor = base.value / require_month(proxy, last_actual, "gold_proxy gap anchor")
            result[month] = AssetPoint(raw * factor, "gold_proxy", source_value=raw,
                                       scale_factor=factor, anchor_date=base.observed, is_gap_fill=True)
    return result


def metals_asset(months: list[date], proxy: dict[date, float],
                 observed: dict[date, Observation]) -> dict[date, AssetPoint]:
    anchor = require_month(observed, METAL_SWITCH, "imci") if months[-1] >= METAL_SWITCH else None
    result = scale_to(proxy, [m for m in months if m < METAL_SWITCH], "metals_proxy", METAL_SWITCH, anchor)
    result.update((m, quote(require_month(observed, m, "imci"), "imci"))
                  for m in months if m >= METAL_SWITCH)
    return result


def monthly_market(snapshot: Snapshot, upper: date, *, proxy_only: bool = False) -> MarketData:
    if proxy_only and snapshot.kind != "historical":
        raise DataError("proxy-only backtest requires a historical snapshot")
    if upper <= START:
        raise DataError(f"cutoff {upper}: backtest needs at least two months from {START}")
    inputs = {
        key: monthly(snapshot.series.get(key, []))
        for key in ("ndx", "fx", "cba02551", "cba05201", "au9999", "imci", *COMMODITIES)
    }
    end = coverage_end(inputs, upper, proxy_only=proxy_only)
    if end <= START:
        raise DataError(f"cutoff {end}: backtest needs at least two months from {START}")
    months = month_range(START, end)
    for month in months:
        for key in ("ndx", "fx"):
            require_month(inputs[key], month, key)
    inputs["deposit"] = monthly_deposit(snapshot.series.get("deposit", []), months)
    proxies = {"bond": bond_proxy(inputs["deposit"]), "gold": gold_proxy(months, inputs),
               "metals": metals_proxy(months, inputs)}
    for key, points in proxies.items():
        for month, value in points.items():
            if not math.isfinite(value) or value <= 0:
                raise DataError(f"{key} proxy: invalid level in {month:%Y-%m}")
    if proxy_only:
        legs = {}
        for key, label in (("bond", "deposit_proxy"), ("gold", "gold_proxy"), ("metals", "metals_proxy")):
            levels = [(m, require_month(proxies[key], m, label)) for m in months]
            legs[key] = {m: AssetPoint(value, label, source_value=value) for m, value in levels}
    else:
        legs = {
            "bond": bond_asset(months, proxies["bond"], inputs),
            "gold": gold_asset(months, proxies["gold"], inputs["au9999"]),
            "metals": metals_asset(months, proxies["metals"], inputs["imci"]),
        }
    legs["ndx"] = {
        m: AssetPoint(inputs["ndx"][m].value * inputs["fx"][m].value, "ndx",
                      inputs["ndx"][m].observed, inputs["ndx"][m].value, inputs["fx"][m].value)
        for m in months
    }
    return MarketData(months, {key: legs[key] for key in TARGET_WEIGHTS}, proxies, inputs, proxy_only)
