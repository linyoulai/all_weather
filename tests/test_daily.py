"""Daily-frequency drawdown tests."""

import unittest
from datetime import date

from all_weather.daily import daily_max_drawdowns, monthly_max_drawdowns, proxy_levels


class DailyDrawdownTests(unittest.TestCase):
    def _flat_market(self):
        months = [date(2000, 3, 31), date(2000, 4, 30), date(2000, 5, 31)]
        flat = {m: 1.0 for m in months}
        return months, flat

    def test_daily_drawdown_catches_intra_month_extremes(self):
        months, flat = self._flat_market()
        ndx = [
            (date(2000, 3, 31), 100.0),
            (date(2000, 4, 15), 150.0),  # intra-month peak
            (date(2000, 4, 30), 120.0),  # month-end
            (date(2000, 5, 15), 80.0),   # intra-month trough
            (date(2000, 5, 31), 90.0),   # month-end
        ]
        res = daily_max_drawdowns(ndx, months, flat, flat, flat)["buy_hold"]
        # 70% flat + 30% ndx: value = 70 + 0.30 * ndx. Peak 115 at 2000-04-15,
        # trough 94 at 2000-05-15.
        self.assertAlmostEqual(res[1], 94 / 115 - 1)
        self.assertEqual(res[2], date(2000, 4, 15))
        self.assertEqual(res[3], date(2000, 5, 15))

    def test_daily_is_deeper_than_month_end(self):
        months, flat = self._flat_market()
        ndx = [
            (date(2000, 3, 31), 100.0),
            (date(2000, 4, 15), 150.0),
            (date(2000, 4, 30), 120.0),
            (date(2000, 5, 15), 80.0),
            (date(2000, 5, 31), 90.0),
        ]
        daily = daily_max_drawdowns(ndx, months, flat, flat, flat)["buy_hold"][1]
        monthly = monthly_max_drawdowns(
            months, {date(2000, 3, 31): 100.0, date(2000, 4, 30): 120.0,
                     date(2000, 5, 31): 90.0}, flat, flat, flat)["buy_hold"][1]
        self.assertLess(daily, monthly)

    def test_rebalance_trims_the_ndx_leg(self):
        months, flat = self._flat_market()
        ndx = [
            (date(2000, 3, 31), 100.0),
            (date(2000, 4, 15), 150.0),
            (date(2000, 4, 30), 120.0),
            (date(2000, 5, 15), 80.0),
            (date(2000, 5, 31), 90.0),
        ]
        monthly = daily_max_drawdowns(ndx, months, flat, flat, flat)["monthly"]
        buy_hold = daily_max_drawdowns(ndx, months, flat, flat, flat)["buy_hold"]
        # Monthly rebalancing caps the ndx exposure, so it cannot fall as far as
        # buy-and-hold once ndx has drifted up and then crashes.
        self.assertGreater(monthly[1], buy_hold[1])

    def test_proxy_levels_require_a_rate_and_prices(self):
        months = [date(2000, 3, 31), date(2000, 4, 30)]
        deposits = {date(1999, 6, 10): 0.0288}
        commodity = {key: {m: 1.0 for m in months}
                     for key in ("gold", "copper", "aluminum", "lead", "zinc")}
        bond, gold, metals = proxy_levels(months, deposits, commodity, fx=8.28)
        self.assertEqual(bond[months[0]], 100.0)  # first month is the base
        self.assertGreater(bond[months[1]], 100.0)  # positive carry
        self.assertAlmostEqual(gold[months[0]], 8.28 / 31.1034768)


if __name__ == "__main__":
    unittest.main()
