import unittest
from datetime import date
from pathlib import Path

from all_weather.analysis import STRATEGIES, portfolio_paths
from all_weather.data import DataError, Observation, open_snapshot
from all_weather.dca import START, DailyMarket, accumulate, comparison_rows, daily_market
from all_weather.model import AssetPoint, TARGET_WEIGHTS


class DailyContributionTests(unittest.TestCase):
    def test_contributions_buy_at_each_close(self):
        navs = [100.0, 50.0, 100.0]
        accounts = accumulate(navs, 100)
        self.assertEqual([point.units for point in accounts], [1, 3, 4])
        self.assertEqual([point.cost for point in accounts], [100, 200, 300])
        self.assertEqual([point.value for point in accounts], [100, 150, 400])
        self.assertEqual([point.total_return for point in accounts], [0, -0.25, 1 / 3])
        self.assertEqual(accumulate(navs, 20)[-1].total_return, 1 / 3)

    def test_invalid_daily_amount(self):
        for amount in (0, -1, float("inf"), float("nan")):
            with self.subTest(amount=amount), self.assertRaises(DataError):
                accumulate([100], amount)

    def test_performance_combines_asset_and_strategy_returns_on_the_same_dates(self):
        days = [START, date(1986, 1, 6), date(1986, 1, 31), date(1986, 2, 28)]
        market = DailyMarket(days, {}, set(days[2:]), {}, {})
        lump_sums = {"annual": [1.0, 0.5, 1.1, 1.2], "ndx": [1.0, 0.4, 1.0, 0.9],
                     "gold": [1.0, 1.0, 1.0, 1.0]}
        accounts = {key: accumulate([100 * value for value in lump_sums[key]], 100)
                    for key in ("annual", "ndx")}
        strategy, asset, gold = comparison_rows(market, lump_sums, accounts, 100)
        self.assertEqual((strategy["start"], strategy["end"]), (days[0], days[-1]))
        self.assertEqual((asset["start"], asset["end"]), (days[0], days[-1]))
        self.assertAlmostEqual(strategy["lump_sum_return"], 0.2)
        self.assertEqual(strategy["dca_return"], accounts["annual"][-1].total_return)
        self.assertEqual(strategy["max_drawdown"], 0)
        self.assertAlmostEqual(asset["max_drawdown"], -0.1)
        self.assertEqual(asset["dca_return"], accounts["ndx"][-1].total_return)
        self.assertIsNone(gold["dca_return"])

    def test_rebalancing_occurs_only_on_scheduled_month_closes(self):
        days = [date(1986, 11, 28), date(1986, 12, 1), date(1986, 12, 31), date(1987, 1, 30)]
        assets = {key: {day: AssetPoint(100, key) for day in days} for key in TARGET_WEIGHTS}
        assets["ndx"][days[1]] = AssetPoint(200, "ndx")
        assets["ndx"][days[2]] = AssetPoint(200, "ndx")
        assets["ndx"][days[3]] = AssetPoint(300, "ndx")
        paths = portfolio_paths(days, assets, {days[2], days[3]})
        self.assertEqual(paths.keys(), STRATEGIES.keys())
        for key in ("monthly", "quarterly", "annual", "annual_ndx_bond"):
            self.assertFalse(paths[key][1].rebalanced)
            self.assertTrue(paths[key][2].rebalanced)
            self.assertEqual(paths[key][2].ending_weights, STRATEGIES[key].target_weights)
        self.assertTrue(paths["monthly"][3].rebalanced)
        self.assertFalse(paths["annual"][3].rebalanced)
        self.assertFalse(any(point.rebalanced for point in paths["buy_hold"]))
        self.assertAlmostEqual(paths["annual_ndx_bond"][3].nav, 187.5)


class DailyMarketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.snapshot = open_snapshot(root / "data" / "historical_snapshot")
        cls.last = date(1986, 1, 31)
        cls.no_fx = date(1986, 1, 20)
        close = next(point for point in cls.snapshot.series["ndx"] if point.day == cls.last)
        cls.quotes = [
            Observation(START, 131.25, START),
            Observation(cls.no_fx, 130, cls.no_fx),
            close,
        ]

    def test_real_fx_is_backward_filled_and_proxy_changes_at_month_close(self):
        market = daily_market(self.snapshot, self.quotes, self.last)
        self.assertEqual(market.days, [START, self.no_fx, self.last])
        self.assertEqual(market.month_closes, {self.last})
        self.assertEqual(market.fx[self.no_fx].observed, date(1986, 1, 17))
        self.assertAlmostEqual(market.assets["ndx"][START].level_cny, 131.25 * 3.2095)
        self.assertEqual(market.proxy_month[START], date(1985, 12, 31))
        self.assertEqual(market.proxy_month[self.no_fx], date(1985, 12, 31))
        self.assertEqual(market.proxy_month[self.last], self.last)
        self.assertEqual(market.assets["bond"][START], market.assets["bond"][self.no_fx])

    def test_rejects_missing_first_day_or_missing_month_close(self):
        with self.assertRaisesRegex(DataError, "1986-01-02"):
            daily_market(self.snapshot, self.quotes[1:], self.last)
        with self.assertRaisesRegex(DataError, "snapshot close"):
            daily_market(self.snapshot, self.quotes[:-1], self.last)
