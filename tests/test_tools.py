"""Tests: run every tool on the sample data and check the output is sensible.

Run from the repository root:
    python -m unittest discover -s tests
"""

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
DATA = os.path.join(ROOT, "sample_data")
VISITS = os.path.join(DATA, "visit_history.csv")
CAPACITY = os.path.join(DATA, "caregiver_capacity.csv")
TRACKING = os.path.join(DATA, "service_tracking.csv")
TERRITORIES = {"Central", "North", "South"}

TOOL_NAMES = [
    "demand_profile", "demand_variability", "seasonality_indices", "demand_forecast",
    "forecast_accuracy", "staffing_requirements", "capacity_gap", "scenario_comparison",
    "safety_capacity", "unmet_demand_tracker",
]


def run_tool(name, *args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, os.path.join(TOOLS, name + ".py")] + list(args),
                          cwd=ROOT, env=env, capture_output=True, text=True)


def run_csv(name, *args):
    result = run_tool(name, *args)
    if result.returncode != 0:
        raise AssertionError("%s failed: %s" % (name, result.stderr))
    return list(csv.DictReader(io.StringIO(result.stdout)))


class ToolTests(unittest.TestCase):

    def test_sample_data_present(self):
        for path in (VISITS, CAPACITY, TRACKING):
            self.assertTrue(os.path.isfile(path), path)
        with open(VISITS, newline="") as handle:
            self.assertEqual(len(list(csv.DictReader(handle))), 312)

    def test_exactly_ten_tools_with_help(self):
        scripts = sorted(f[:-3] for f in os.listdir(TOOLS)
                         if f.endswith(".py") and f != "common.py")
        self.assertEqual(scripts, sorted(TOOL_NAMES))
        for name in TOOL_NAMES:
            result = run_tool(name, "--help")
            self.assertEqual(result.returncode, 0, name)
            self.assertIn("usage:", result.stdout)

    def test_demand_profile_week_and_month(self):
        weekly = run_csv("demand_profile", VISITS)
        self.assertEqual(len(weekly), 312)
        monthly = run_csv("demand_profile", VISITS, "--period", "month")
        self.assertEqual(len(monthly), 24 * 3)
        self.assertEqual({r["territory"] for r in monthly}, TERRITORIES)
        self.assertAlmostEqual(sum(float(r["service_hours"]) for r in weekly),
                               sum(float(r["service_hours"]) for r in monthly), delta=1.0)
        self.assertEqual(sum(int(r["visits"]) for r in weekly),
                         sum(int(r["visits"]) for r in monthly))
        for period in {r["period"] for r in monthly}:
            share = sum(float(r["share_of_period_hours_pct"])
                        for r in monthly if r["period"] == period)
            self.assertAlmostEqual(share, 100.0, delta=0.3)

    def test_demand_variability(self):
        rows = run_csv("demand_variability", VISITS)
        self.assertEqual({r["territory"] for r in rows}, TERRITORIES | {"ALL"})
        for row in rows:
            self.assertEqual(int(row["weeks"]), 104)
            self.assertGreater(float(row["coefficient_of_variation"]), 0)
            self.assertLess(float(row["coefficient_of_variation"]), 1)
            self.assertGreaterEqual(float(row["peak_to_average"]), 1)
            self.assertLessEqual(float(row["trough_to_average"]), 1)
            self.assertAlmostEqual(float(row["sd_weekly_hours"]) / float(row["mean_weekly_hours"]),
                                   float(row["coefficient_of_variation"]), places=2)

    def test_seasonality_indices(self):
        rows = run_csv("seasonality_indices", VISITS, "--period", "month")
        self.assertEqual(len(rows), 36)
        for territory in TERRITORIES:
            group = [r for r in rows if r["territory"] == territory]
            weights = [int(r["weeks_observed"]) for r in group]
            weighted = sum(w * float(r["seasonality_index"]) for w, r in zip(weights, group))
            self.assertAlmostEqual(weighted / sum(weights), 1.0, places=3)
            index = {int(r["period"]): float(r["seasonality_index"]) for r in group}
            self.assertGreater(index[1], index[7])  # winter above summer in the sample data
        weekly = run_csv("seasonality_indices", VISITS, "--period", "week",
                         "--territory", "North")
        self.assertEqual(len(weekly), 52)

    def test_demand_forecast(self):
        rows = run_csv("demand_forecast", VISITS, "--horizon", "6")
        self.assertEqual(len(rows), 3 * 2 * 6)
        self.assertEqual({r["method"] for r in rows}, {"ma", "ses"})
        self.assertEqual(min(r["week_start"] for r in rows), "2025-12-29")
        for row in rows:
            self.assertGreater(float(row["forecast_hours"]), 0)
        # moving average must equal the mean of the last four observed weeks
        with open(VISITS, newline="") as handle:
            north = [float(r["service_hours"]) for r in csv.DictReader(handle)
                     if r["territory"] == "North"]
        expected = sum(north[-4:]) / 4
        got = [float(r["forecast_hours"]) for r in rows
               if r["territory"] == "North" and r["method"] == "ma"]
        self.assertAlmostEqual(got[0], expected, delta=0.06)

    def test_forecast_accuracy(self):
        for mode in ("fixed", "rolling"):
            rows = run_csv("forecast_accuracy", VISITS, "--holdout", "12", "--mode", mode)
            self.assertEqual(len(rows), 9)
            for row in rows:
                self.assertEqual(int(row["train_weeks"]), 92)
                self.assertGreaterEqual(float(row["mae_hours"]), 0)
                self.assertGreater(float(row["mape_pct"]), 0)
                self.assertLess(float(row["mape_pct"]), 50)
                self.assertLessEqual(abs(float(row["bias_hours"])), float(row["mae_hours"]) + 0.1)

    def test_staffing_requirements_from_forecast(self):
        with tempfile.TemporaryDirectory() as tmp:
            forecast = os.path.join(tmp, "forecast.csv")
            result = run_tool("demand_forecast", VISITS, "--method", "ses", "-o", forecast)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            rows = run_csv("staffing_requirements", forecast)
        self.assertEqual(len(rows), 24)
        for row in rows:
            self.assertAlmostEqual(float(row["direct_hours_per_fte"]), 28.16)
            self.assertAlmostEqual(float(row["required_fte"]),
                                   float(row["demand_hours"]) / 28.16, delta=0.01)
            self.assertGreaterEqual(float(row["required_fte_rounded"]),
                                    float(row["required_fte"]) - 0.005)
            self.assertEqual(float(row["required_fte_rounded"]) % 0.5, 0)

    def test_capacity_gap(self):
        rows = run_csv("capacity_gap", TRACKING, CAPACITY, "--hours-column", "authorized_hours")
        self.assertEqual(len(rows), 312)
        self.assertTrue({r["status"] for r in rows} <= {"shortage", "balanced", "surplus"})
        self.assertIn("shortage", {r["status"] for r in rows})
        for row in rows:
            self.assertAlmostEqual(float(row["gap_hours"]),
                                   float(row["available_hours"]) - float(row["required_hours"]),
                                   delta=0.2)
        summary = run_csv("capacity_gap", TRACKING, CAPACITY, "--hours-column",
                          "authorized_hours", "--summary")
        self.assertEqual(len(summary), 3)
        for row in summary:
            parts = sum(int(row[k]) for k in ("shortage_weeks", "balanced_weeks", "surplus_weeks"))
            self.assertEqual(parts, int(row["weeks"]))

    def test_scenario_comparison(self):
        rows = run_csv("scenario_comparison", VISITS, "--capacity-file", CAPACITY)
        self.assertEqual([r["scenario"] for r in rows], ["low", "expected", "peak"])
        demand = [float(r["demand_hours"]) for r in rows]
        self.assertTrue(demand[0] < demand[1] < demand[2])
        for row in rows:
            self.assertAlmostEqual(float(row["delivered_hours"]) + float(row["shortage_hours"]),
                                   float(row["demand_hours"]), delta=0.2)
            self.assertLessEqual(float(row["service_attainment_pct"]), 100.0)
            self.assertGreater(float(row["weekly_cost"]), 0)
        tight = run_csv("scenario_comparison", VISITS, "--capacity-hours", "3000",
                        "--max-flex-share", "0.05")
        self.assertGreater(float(tight[2]["shortage_hours"]), 0)
        self.assertAlmostEqual(float(tight[2]["flex_hours_used"]), 150.0)
        self.assertLess(float(tight[2]["service_attainment_pct"]), 100.0)

    def test_safety_capacity(self):
        rows = run_csv("safety_capacity", VISITS, "--service-level", "0.95")
        self.assertEqual({r["territory"] for r in rows}, TERRITORIES | {"ALL"})
        for row in rows:
            self.assertAlmostEqual(float(row["z_value"]), 1.645, places=3)
            self.assertAlmostEqual(float(row["buffer_hours"]),
                                   1.645 * float(row["sd_weekly_hours"]), delta=0.5)
            self.assertGreater(float(row["target_fte"]), float(row["buffer_fte"]))
        higher = run_csv("safety_capacity", VISITS, "--service-level", "0.99")
        for low, high in zip(rows, higher):
            self.assertGreater(float(high["buffer_hours"]), float(low["buffer_hours"]))

    def test_unmet_demand_tracker(self):
        rows = run_csv("unmet_demand_tracker", TRACKING)
        self.assertEqual(len(rows), 12)
        self.assertEqual({r["demand_level"] for r in rows}, {"low", "medium", "peak"})
        for territory in TERRITORIES | {"ALL"}:
            group = {r["demand_level"]: r for r in rows if r["territory"] == territory}
            self.assertEqual(sum(int(r["weeks"]) for r in group.values()),
                             312 if territory == "ALL" else 104)
            self.assertGreater(float(group["peak"]["mean_authorized_hours"]),
                               float(group["low"]["mean_authorized_hours"]))
            for row in group.values():
                self.assertGreaterEqual(float(row["total_unmet_hours"]), 0)
                self.assertGreaterEqual(float(row["max_wait_days"]), float(row["mean_wait_days"]))

    def test_json_and_markdown_output(self):
        result = run_tool("demand_variability", VISITS, "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 4)
        result = run_tool("scenario_comparison", VISITS, "--capacity-hours", "4500",
                          "--format", "md")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), 5)
        self.assertTrue(all(line.startswith("|") for line in lines))

    def test_bad_input_exits_non_zero(self):
        missing = os.path.join(DATA, "does_not_exist.csv")
        calls = {
            "demand_profile": [missing],
            "demand_variability": [missing],
            "seasonality_indices": [missing],
            "demand_forecast": [missing],
            "forecast_accuracy": [missing],
            "staffing_requirements": [missing],
            "capacity_gap": [missing, CAPACITY],
            "scenario_comparison": [missing, "--capacity-hours", "100"],
            "safety_capacity": [missing],
            "unmet_demand_tracker": [missing],
        }
        for name, args in calls.items():
            result = run_tool(name, *args)
            self.assertNotEqual(result.returncode, 0, name)
            self.assertIn("error:", result.stderr, name)
            self.assertNotIn("Traceback", result.stderr, name)

    def test_wrong_columns_and_bad_parameters(self):
        checks = [
            ("demand_profile", [CAPACITY]),                       # no service_hours column
            ("unmet_demand_tracker", [VISITS]),                   # no authorized_hours column
            ("staffing_requirements", [VISITS]),                  # no forecast_hours column
            ("demand_forecast", [VISITS, "--alpha", "1.5"]),
            ("forecast_accuracy", [VISITS, "--holdout", "500"]),
            ("safety_capacity", [VISITS, "--service-level", "1.2"]),
            ("demand_variability", [VISITS, "--territory", "Nowhere"]),
            ("staffing_requirements", [VISITS, "--hours-column", "service_hours",
                                       "--shrinkage", "1"]),
        ]
        for name, args in checks:
            result = run_tool(name, *args)
            self.assertEqual(result.returncode, 2, "%s %s" % (name, args))
            self.assertIn("error:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_non_numeric_value_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.csv")
            with open(path, "w", newline="") as handle:
                handle.write("week_start,territory,visits,service_hours\n"
                             "2025-01-06,North,10,abc\n")
            result = run_tool("demand_profile", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("non-numeric", result.stderr)


if __name__ == "__main__":
    unittest.main()
