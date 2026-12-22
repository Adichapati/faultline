import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from faultline.anomaly import Finder
from faultline.evidence import Point, Series
from faultline.metric_model import is_anomaly, nonconformity, reference_values


class MetricModelTest(unittest.TestCase):
    def test_learned_normal_profile_accepts_small_variation_and_flags_large_changes(self):
        count_history = [1000.0] * 14
        rate_history = [0.90] * 14
        self.assertFalse(is_anomaly("scan_row_count", 1020.0, count_history))
        self.assertTrue(is_anomaly("scan_row_count", 1200.0, count_history))
        self.assertFalse(is_anomaly("on_time_rate", 0.91, rate_history))
        self.assertTrue(is_anomaly("on_time_rate", 0.98, rate_history))

    def test_uncertain_inputs_abstain(self):
        self.assertIsNone(is_anomaly("scan_row_count", 1500, [1000, 1000]))
        self.assertIsNone(is_anomaly("scan_row_count", 1500, [0, 0, 0]))
        self.assertIsNone(is_anomaly("", 1500, [1000, 1000, 1000]))
        self.assertIsNone(nonconformity("scan_row_count", float("nan"), [1000] * 3))

    def test_weekday_reference_uses_only_prior_matching_days_when_available(self):
        start = datetime(2026, 1, 5, tzinfo=timezone.utc)  # Monday
        history = [SimpleNamespace(time=start + timedelta(days=i), value=100 + i) for i in range(21)]
        baseline = reference_values(history, start + timedelta(days=21))
        self.assertEqual(baseline, [100, 107, 114])

    def test_uncertain_model_result_falls_back_to_existing_rule(self):
        history = [SimpleNamespace(time=datetime(2026, 1, day, tzinfo=timezone.utc), value=100)
                   for day in (1, 2, 3)]
        # An empty metric name has no learned group, so the legacy rule still decides.
        self.assertTrue(Finder.differs("", 130, [100, 100, 100], history,
                                       datetime(2026, 1, 4, tzinfo=timezone.utc)))

    def test_finder_measure_uses_the_learned_metric_model(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        points = [Point(start + timedelta(days=index), 1000.0, "metrics.csv", f"L{index + 1}")
                  for index in range(28)]
        points.append(Point(start + timedelta(days=28), 900.0, "metrics.csv", "L29"))
        finder = object.__new__(Finder)
        finder.now = None
        finder.until = points[-1].time
        measured = finder.measure(Series("orders row_count", "orders", "row_count", points))
        self.assertTrue(measured["odd"])

    def test_shipped_profile_records_only_normal_simulator_training(self):
        profile_path = Path(__file__).parents[1] / "faultline" / "metric_model.json"
        profile = json.loads(profile_path.read_text("utf-8"))
        setup = profile["training_setup"]
        self.assertFalse(setup["scenario_modules_or_incident_labels_used"])
        self.assertGreaterEqual(setup["normal_examples"]["relative"], 1000)
        self.assertGreaterEqual(setup["normal_examples"]["absolute"], 1000)
        self.assertIn("not production", profile["training_source"])


if __name__ == "__main__":
    unittest.main()
