import csv
import json
import math
import statistics
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from all_weather.analysis import backtest, drawdowns, overlap, performance
from all_weather.calendar import cutoff_month, month_range
from all_weather.data import (
    DataError, Observation, canonical_csv, checked, freeze_snapshot, monthly, open_snapshot,
)
from all_weather.demo import create_demo_snapshot
from all_weather.model import (
    BOND_BRIDGE, BOND_TARGET, GOLD_SWITCH, GRAMS_PER_TROY_OUNCE, METAL_SWITCH, START,
    TARGET_WEIGHTS, AssetPoint, MarketData, bond_growth, gold_proxy, metals_proxy, monthly_market,
)
from all_weather.report import generate


def date_(value: str) -> date:
    return date.fromisoformat(value)


def point(month: date, value: float) -> Observation:
    return Observation(month, value, month)


class ImportTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def freeze(self, inputs: dict) -> Path:
        config = self.root / "inputs.json"
        config.write_text(json.dumps({"series": inputs}), encoding="utf-8")
        directory = self.root / "snapshot"
        freeze_snapshot(config, directory)
        return directory

    def test_adapters_keep_the_last_observed_date_and_checksum(self):
        (self.root / "fred.csv").write_text(
            "observation_date,DEXCHUS\n1985-01-29,2.81\n1985-01-30,2.82\n"
            "1985-01-31,.\n1985-02-28,2.87\n", encoding="utf-8"
        )
        (self.root / "ndx.csv").write_text(
            "Trade Date,Index Value\n02/28/1985,130\n01/31/1985,125\n", encoding="utf-8"
        )
        (self.root / "pink.csv").write_text(
            "Month,Gold,Aluminum\n1985M01,303.12,1500\n1985M02,304.35,1542\n", encoding="utf-8"
        )
        snapshot_dir = self.freeze({
            "fx": {"path": "fred.csv", "format": "fred", "source": "FRED"},
            "ndx": {"path": "ndx.csv", "format": "nasdaq", "source": "Nasdaq"},
            "gold": {"path": "pink.csv", "format": "pink-sheet", "source": "World Bank"},
        })
        snapshot = open_snapshot(snapshot_dir)
        fx = monthly(snapshot.series["fx"])
        self.assertEqual(fx[START].observed, date_("1985-01-30"))
        self.assertEqual(fx[START].value, 2.82)
        self.assertEqual(snapshot.series["ndx"][0].value, 125)
        self.assertIsNone(snapshot.series["gold"][0].observed)
        self.assertEqual(snapshot.kind, "historical")
        with (snapshot_dir / "fx.csv").open("a") as out:
            out.write("1985-03-29,2.9,1985-03-29\n")
        with self.assertRaisesRegex(DataError, "checksum mismatch"):
            open_snapshot(snapshot_dir)

    def test_canonical_rejects_unsorted_duplicate_invalid_and_misdated_prices(self):
        source = self.root / "points.csv"
        cases = [
            ("1985-02-28,2,1985-02-28\n1985-01-31,3,1985-01-31", "out-of-order"),
            ("1985-01-31,2,1985-01-30\n1985-01-31,3,1985-01-31", "duplicate"),
            ("1985-01-31,NaN,1985-01-31", "positive and finite"),
            ("1985-01-31,0,1985-01-31", "positive and finite"),
            ("1985-01-31,2,1984-12-31", "same month"),
            ("1985-01-31,2,1985-02-01", "later than"),
        ]
        for rows, error in cases:
            with self.subTest(error=error):
                source.write_text("date,value,observation_date\n" + rows + "\n", encoding="utf-8")
                with self.assertRaisesRegex(DataError, error):
                    checked(canonical_csv(source, "ndx"), "ndx")

    def test_failed_freeze_leaves_no_partial_snapshot(self):
        (self.root / "ndx.csv").write_text("date,value\n1985-01-31,125\n", encoding="utf-8")
        with self.assertRaises(FileNotFoundError):
            self.freeze({
                "ndx": {"path": "ndx.csv", "source": "test"},
                "zinc": {"path": "unavailable.csv", "source": "test"},
            })
        self.assertFalse((self.root / "snapshot").exists())

    def test_pink_sheet_workbook_imports_only_monthly_price_columns(self):
        workbook = self.root / "pink.xlsx"
        main_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        relationship_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        with ZipFile(workbook, "w") as book:
            book.writestr("xl/workbook.xml", f'<workbook xmlns="{main_ns}" xmlns:r="{relationship_ns}">'
                          '<sheets><sheet name="Monthly Indices" r:id="rId1"/>'
                          '<sheet name="Monthly Prices" r:id="rId2"/></sheets></workbook>')
            book.writestr("xl/_rels/workbook.xml.rels", '<Relationships>'
                          '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                          '<Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>')
            book.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main_ns}">'
                          '<si><t>Gold</t></si><si><t>Aluminum spot</t></si><si><t>1985M01</t></si></sst>')
            book.writestr("xl/worksheets/sheet2.xml", f'<worksheet xmlns="{main_ns}"><sheetData>'
                          '<row><c r="C5" t="s"><v>0</v></c><c r="AB5" t="s"><v>1</v></c></row>'
                          '<row><c r="A7" t="s"><v>2</v></c><c r="C7"><v>303.12</v></c>'
                          '<c r="AB7"><v>1450</v></c></row>'
                          '<row><c r="A8" t="inlineStr"><is><t>1985M02</t></is></c>'
                          '<c r="C8" t="inlineStr"><is><t>…</t></is></c>'
                          '<c r="AB8"><v>1460</v></c></row></sheetData></worksheet>')
        config = {
            key: {"path": workbook.name, "format": "pink-sheet-xlsx", "source": "World Bank"}
            for key in ("gold", "aluminum")
        }
        snapshot = open_snapshot(self.freeze(config))
        self.assertEqual(snapshot.series["gold"], [Observation(START, 303.12, None)])
        self.assertEqual([p.value for p in snapshot.series["aluminum"]], [1450, 1460])
        self.assertEqual(snapshot.sources["gold"]["raw_sha256"], snapshot.sources["aluminum"]["raw_sha256"])

    def test_cutoff_uses_only_complete_months(self):
        today = date_("2025-12-31")
        self.assertEqual(cutoff_month(None, today), date_("2025-11-30"))
        self.assertEqual(cutoff_month("2026-02", today), date_("2025-11-30"))
        self.assertEqual(cutoff_month("2025-03-15", today), date_("2025-02-28"))
        self.assertEqual(cutoff_month("2025-03-31", today), date_("2025-03-31"))
        self.assertEqual(cutoff_month("2024-02", today), date_("2024-02-29"))


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        create_demo_snapshot(cls.directory / "snapshot")
        cls.snapshot = open_snapshot(cls.directory / "snapshot")
        cls.market = monthly_market(cls.snapshot, date_("2026-11-30"))

    def test_bond_carry_and_repricing(self):
        self.assertAlmostEqual(bond_growth(0.048, 0.048), 1.048 ** (1 / 12))
        expected = statistics.mean(
            0.03 * sum(1 / 1.05 ** (k - 1 / 12) for k in range(1, term + 1))
            + 1 / 1.05 ** (term - 1 / 12) for term in (7, 8, 9, 10)
        )
        self.assertAlmostEqual(bond_growth(0.03, 0.05), expected)
        self.assertLess(expected, 1)

    def test_commodity_weighting_and_fx(self):
        feb = date_("1985-02-28")
        prices = {
            "copper": (100, 110), "aluminum": (100, 120),
            "lead": (100, 90), "zinc": (100, 130),
            "fx": (2.0, 3.0), "gold": (300, 320),
        }
        inputs = {key: {START: point(START, x), feb: point(feb, y)} for key, (x, y) in prices.items()}
        metal = metals_proxy([START, feb], inputs)
        self.assertEqual(metal[START], 100)
        self.assertAlmostEqual(metal[feb], 100 * 1.5 * (1 + 0.663 * 0.1 + 0.1306 * 0.2
                                                      - 0.05 * 0.1 + 0.1564 * 0.3))
        self.assertAlmostEqual(gold_proxy([START, feb], inputs)[feb], 960 / GRAMS_PER_TROY_OUNCE)

    def test_handoffs_keep_the_previous_series_returns(self):
        market = self.market
        for asset, boundary, old, new in (
            ("bond", BOND_BRIDGE, market.proxies["bond"], "cba02551"),
            ("gold", GOLD_SWITCH, market.proxies["gold"], "au9999"),
            ("metals", METAL_SWITCH, market.proxies["metals"], "imci"),
            ("bond", BOND_TARGET, {m: p.value for m, p in market.inputs["cba02551"].items()},
             "cba05201"),
        ):
            with self.subTest(boundary=boundary):
                old_month = market.months[market.months.index(boundary) - 1]
                current = market.assets[asset][boundary]
                previous = market.assets[asset][old_month]
                self.assertAlmostEqual(current.level_cny / previous.level_cny, old[boundary] / old[old_month])
                self.assertEqual(current.source, new)
                if boundary != BOND_BRIDGE:
                    self.assertEqual(current.level_cny, market.inputs[new][boundary].value)

    def test_gold_gap_uses_the_previous_actual_close(self):
        last_observed = None
        consecutive_gap = 0
        saw_multiple = False
        market = self.market
        for month in market.months:
            if month < GOLD_SWITCH:
                continue
            p = market.assets["gold"][month]
            if not p.is_gap_fill:
                last_observed = month
                consecutive_gap = 0
                self.assertEqual(p.source, "au9999")
                continue
            consecutive_gap += 1
            saw_multiple = saw_multiple or consecutive_gap >= 2
            quote = market.inputs["au9999"][last_observed]
            expected = quote.value * market.proxies["gold"][month] / market.proxies["gold"][last_observed]
            self.assertAlmostEqual(p.level_cny, expected)
            self.assertEqual(p.anchor_date, quote.observed)
            self.assertIsNone(p.observation_date)
        self.assertTrue(saw_multiple)

    def test_gap_in_ndx_and_bond_overlap_is_rejected(self):
        for key, month in (("ndx", date_("1985-03-31")), ("cba02551", BOND_TARGET)):
            with self.subTest(key=key):
                series = self.snapshot.series[key]
                removed = monthly(series)[month]
                modified = type(self.snapshot)(self.snapshot.kind,
                                              {**self.snapshot.series, key: [p for p in series if p != removed]},
                                              self.snapshot.sources, self.snapshot.sha256)
                with self.assertRaisesRegex(DataError, f"{key}.*{month:%Y-%m}"):
                    monthly_market(modified, date_("2025-12-31"))

    def test_cutoff_before_handoffs_uses_no_future_anchor_and_keeps_returns(self):
        short = monthly_market(self.snapshot, date_("1997-09-30"))
        self.assertEqual(short.months[-1], date_("1997-09-30"))
        for key in ("bond", "gold", "metals"):
            self.assertIsNone(short.assets[key][START].anchor_date)
            self.assertAlmostEqual(
                short.assets[key][short.months[-1]].level_cny / short.assets[key][START].level_cny,
                self.market.assets[key][short.months[-1]].level_cny / self.market.assets[key][START].level_cny,
            )

    def test_latest_common_month_follows_the_shortest_market_archive(self):
        series = {**self.snapshot.series, "imci": self.snapshot.series["imci"][:-1]}
        limited = type(self.snapshot)(self.snapshot.kind, series, self.snapshot.sources, self.snapshot.sha256)
        self.assertEqual(monthly_market(limited, date_("2026-11-30")).months[-1], date_("2025-11-30"))

    def test_full_period_proxy_backtest_uses_historical_inputs_and_keeps_strict_mode(self):
        path = Path(__file__).resolve().parents[1] / "data/historical_snapshot"
        snapshot = open_snapshot(path)
        end = date_("2026-11-30")
        with self.assertRaisesRegex(DataError, "cba05201"):
            monthly_market(snapshot, end)
        with self.assertRaisesRegex(DataError, "requires a historical snapshot"):
            monthly_market(self.snapshot, end, proxy_only=True)

        market = monthly_market(snapshot, date_("2027-01-31"), proxy_only=True)
        self.assertEqual(market.months, month_range(START, end))
        self.assertTrue(market.proxy_only)
        self.assertEqual(market.proxy_only_assets, {"bond", "gold", "metals"})
        self.assertAlmostEqual(market.assets["ndx"][end].level_cny, 27065.43 * 6.6522)
        self.assertEqual(market.inputs["fx"][end].observed, end)
        self.assertEqual(market.inputs["deposit"][end].observed, date_("2012-07-06"))

    def test_main_chart_draws_both_annual_strategies_and_four_assets(self):
        from all_weather.charts import cumulative

        expected = {
            "annual": "年末再平衡", "annual_ndx_bond": "纳指 / 国开债 50/50",
            "bond": "国开债（CBA05201）", "ndx": "纳指 100（人民币）",
            "gold": "黄金（Au99.99）", "metals": "有色金属（IMCI）",
        }
        series = {name: [100, 100 + i] for i, name in enumerate(expected, start=1)}
        market = monthly_market(self.snapshot, date_("1985-02-28"))
        with patch("matplotlib.figure.Figure.savefig", autospec=True) as save:
            cumulative(self.directory / "nav.png", market, series, synthetic=True)
        figure = save.call_args.args[0]
        lines = figure.axes[0].get_lines()
        self.assertEqual([line.get_label() for line in lines], list(expected.values()))
        self.assertEqual([list(line.get_ydata()) for line in lines], list(series.values()))

    def test_demo_report_is_reproducible_and_recalculable(self):
        outputs = [self.directory / "results-one", self.directory / "results-two"]
        for output in outputs:
            generate(self.snapshot, date_("2025-12-31"), "2025-12", 0.02, output)
        for file in ("monthly.csv", "performance.csv", "drawdowns.csv", "handoffs.csv",
                     "run.json", "validation/summary.csv", "validation/gold.csv"):
            self.assertEqual((outputs[0] / file).read_bytes(), (outputs[1] / file).read_bytes())
        with (outputs[0] / "monthly.csv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        with (outputs[0] / "performance.csv").open(encoding="utf-8") as stream:
            all_metrics = {row["series"]: row for row in csv.DictReader(stream)}
        metrics = all_metrics["monthly"]
        self.assertEqual(len(all_metrics), 9)
        mix = all_metrics["annual_ndx_bond"]
        mix_nav = [float(row["annual_ndx_bond_nav"]) for row in rows]
        self.assertEqual(mix_nav[0], 100)
        self.assertAlmostEqual(float(mix["total_return"]), mix_nav[-1] / 100 - 1)
        self.assertTrue(all(float(row[f"annual_ndx_bond_end_weight_{asset}"]) == 0
                            for row in rows for asset in ("gold", "metals")))
        metadata = json.loads((outputs[0] / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["strategies"]["annual_ndx_bond"],
                         {"target_weights": {"bond": 0.5, "ndx": 0.5}, "rebalance_months": [12]})
        self.assertEqual(len(rows), 492)
        self.assertEqual(metrics["data_kind"], "synthetic")
        self.assertEqual(float(rows[0]["monthly_nav"]), 100)
        self.assertAlmostEqual(float(metrics["total_return"]), float(rows[-1]["monthly_nav"]) / 100 - 1)
        monthly_returns = [float(row["monthly_monthly_return"]) for row in rows[1:]]
        self.assertAlmostEqual(float(metrics["annual_volatility"]), statistics.stdev(monthly_returns) * math.sqrt(12))
        self.assertEqual(float(metrics["risk_free_rate_annual"]), 0.02)
        self.assertAlmostEqual(float(metrics["sharpe"]), (
            (statistics.mean(monthly_returns) - (1.02 ** (1 / 12) - 1))
            / statistics.stdev(monthly_returns) * math.sqrt(12)
        ))
        for key in ("bond", "gold", "metals"):
            self.assertTrue((outputs[0] / "validation" / f"{key}.png").is_file())
        self.assertTrue((outputs[0] / "nav_all.png").is_file())
        self.assertIn("合成数据", (outputs[0] / "report.md").read_text(encoding="utf-8"))


class AnalysisTests(unittest.TestCase):
    def test_nasdaq_dotcom_drawdown_uses_cny_month_end_quotes(self):
        reference = Path(__file__).resolve().parents[1] / "data/reference/ndx_dotcom_monthly.csv"
        with reference.open(encoding="utf-8", newline="") as stream:
            observations = list(csv.DictReader(stream))
        months = [date_(row["month_end"]) for row in observations]
        self.assertEqual(months, month_range(date_("1999-12-31"), date_("2002-12-31")))
        levels = [float(row["ndx_usd"]) * float(row["usd_cny"]) for row in observations]
        metrics, _ = performance(months, levels, 0.0)
        self.assertAlmostEqual(metrics["max_drawdown"], -0.8107277050068004)
        self.assertEqual(metrics["deepest_peak"], date_("2000-03-31"))
        self.assertEqual(metrics["deepest_trough"], date_("2002-09-30"))

    def test_rebalance_applies_after_realizing_growth(self):
        months = month_range(START, date_("1985-12-31"))
        assets = {
            key: {m: AssetPoint(100.0 * 2 ** min(i, 3) if key == "ndx" else 100, key)
                  for i, m in enumerate(months)}
            for key in TARGET_WEIGHTS
        }
        runs = backtest(MarketData(months, assets, {}, {}))
        self.assertAlmostEqual(runs["monthly"][1].nav, 130)
        self.assertAlmostEqual(runs["monthly"][2].nav, 169)
        self.assertAlmostEqual(runs["quarterly"][1].ending_weights["ndx"], 60 / 130)
        self.assertAlmostEqual(runs["quarterly"][2].nav, 190)
        self.assertEqual(runs["quarterly"][2].ending_weights, TARGET_WEIGHTS)
        self.assertAlmostEqual(runs["quarterly"][3].nav, 247)
        self.assertAlmostEqual(runs["buy_hold"][3].nav, 310)
        self.assertAlmostEqual(runs["buy_hold"][3].ending_weights["ndx"], 240 / 310)
        for strategy, expected in (
            ("monthly", list(range(2, 13))), ("quarterly", [3, 6, 9, 12]),
            ("annual", [12]), ("buy_hold", []),
        ):
            self.assertEqual([m.month for m, p in zip(months, runs[strategy]) if p.rebalanced], expected)

    def test_equal_weight_stock_bond_strategy_rebalances_after_december_return(self):
        months = month_range(date_("1985-10-31"), date_("1986-01-31"))
        levels = {"bond": [100, 100, 100, 110], "ndx": [100, 200, 300, 150],
                  "gold": [100, 200, 400, 800], "metals": [100, 50, 25, 12.5]}
        assets = {key: {month: AssetPoint(value, key) for month, value in zip(months, values)}
                  for key, values in levels.items()}
        run = backtest(MarketData(months, assets, {}, {}))["annual_ndx_bond"]
        self.assertEqual(run[0].ending_weights, {"bond": 0.5, "ndx": 0.5})
        self.assertAlmostEqual(run[1].ending_weights["ndx"], 2 / 3)
        self.assertEqual(run[2].ending_weights, {"bond": 0.5, "ndx": 0.5})
        self.assertEqual([point.rebalanced for point in run], [False, False, True, False])
        for point, expected in zip(run, [100, 150, 200, 160]):
            self.assertAlmostEqual(point.nav, expected)

    def test_deepest_longest_and_open_events(self):
        months = month_range(START, date_("1985-10-31"))
        levels = [100, 70, 100, 110, 104, 100, 108, 110, 120, 114]
        stats, events = performance(months, levels, 0.02)
        self.assertAlmostEqual(stats["max_drawdown"], -0.30)
        self.assertEqual(stats["deepest_peak"], START)
        self.assertEqual(stats["deepest_recovery"], months[2])
        self.assertEqual(stats["deepest_peak_to_recovery_months"], 2)
        self.assertEqual(stats["deepest_trough_to_recovery_months"], 1)
        self.assertEqual(stats["longest_recovery"], months[7])
        self.assertEqual(stats["longest_trough_to_recovery_months"], 2)
        self.assertEqual(stats["longest_peak_to_recovery_months"], 4)
        self.assertEqual(events[-1].fields()["status"], "尚未修复")
        self.assertEqual(events[-1].fields()["peak_to_through_months"], 1)
        self.assertIsNone(events[-1].fields()["peak_to_recovery_months"])
        self.assertEqual(drawdowns(months[:3], [100, 100, 110]), [])

    def test_open_drawdown_can_be_deepest_and_longest(self):
        months = month_range(START, date_("1985-05-31"))
        stats, _ = performance(months, [100, 110, 90, 95, 93], 0)
        self.assertEqual(stats["deepest_status"], "尚未修复")
        self.assertEqual(stats["longest_status"], "尚未修复")
        self.assertEqual(stats["deepest_peak_to_through_months"], 3)
        self.assertEqual(stats["deepest_trough_to_through_months"], 2)
        self.assertIsNone(stats["longest_recovery"])

    def test_validation_does_not_treat_gaps_as_monthly_returns(self):
        months = month_range(START, date_("1985-05-31"))
        gold = {m: p for m, p in zip(months, [100, 110, 121, 133.1, 133.1])}
        actual = {m: point(m, v) for m, v in zip(months, [100, 120, 0, 130, 143]) if v}
        market = MarketData(months, {}, {"gold": gold}, {"au9999": actual})
        summary, detail = overlap(market, "gold")
        self.assertEqual(summary["paired_months"], 4)
        self.assertEqual(summary["monthly_returns"], 2)
        self.assertEqual(summary["skipped_months"], 1)
        self.assertIsNone(detail[2]["actual_nav"])
        self.assertIsNone(detail[3]["monthly_return_error"])
        self.assertAlmostEqual(summary["annual_tracking_error"], 0)
        self.assertAlmostEqual(summary["monthly_correlation"], 1)
        self.assertAlmostEqual(summary["proxy_total_return"], 0.331)
        self.assertAlmostEqual(summary["actual_total_return"], 0.43)


if __name__ == "__main__":
    unittest.main()
