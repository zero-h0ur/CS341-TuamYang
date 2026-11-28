"""Unit tests for static web data export (config/study_scope.json -> web/public/data/)."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.export_web_data import export_web_data
from src.curated.thresholds import RISK_TIERS, classify_risk_tier


class TestExportWebData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out_dir = Path(cls.tmp.name)
        cls.paths = export_web_data(output_dir=cls.out_dir)
        cls.meta = json.loads(cls.paths["meta"].read_text(encoding="utf-8"))
        cls.station = json.loads(cls.paths["station"].read_text(encoding="utf-8"))
        cls.replay = json.loads(cls.paths["replay"].read_text(encoding="utf-8"))
        cls.kmap = json.loads(cls.paths["khwaeng_map"].read_text(encoding="utf-8"))
        cls.fixtures = json.loads(cls.paths["dev_fixtures"].read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_meta_scope_and_timezone_boundaries(self):
        self.assertEqual(self.meta["scope"]["khwaeng"], "อนุสาวรีย์")
        self.assertEqual(self.meta["scope"]["khet"], "บางเขน")
        self.assertEqual(self.meta["timezone"], "Asia/Bangkok")
        self.assertEqual(self.meta["event_window"]["verified_first_utc"], "2026-09-23T17:00:00Z")
        self.assertEqual(self.meta["event_window"]["verified_last_utc"], "2026-09-26T16:00:00Z")
        self.assertEqual(self.meta["risk_tiers"], RISK_TIERS)
        self.assertIn("สถานีตั้งอยู่ในแขวง", self.meta["scope"]["station_location_note"])
        self.assertNotIn("3.25", self.meta["scope"]["station_location_note"])

    def test_station_completeness_and_baseline_1_to_23_sep(self):
        self.assertEqual(self.station["api_station_id"], 1)
        comp = self.station["event_completeness"]
        self.assertEqual(comp["expected_10min_slots"], 432)
        self.assertEqual(comp["valid_10min_slots"], 421)
        self.assertEqual(len(comp["missing_10min_slots"]), 11)
        self.assertEqual(comp["hours_with_telemetry"], 71)

        base = self.station["baseline_percentiles"]
        self.assertEqual(base["start_date"], "2026-09-01")
        self.assertEqual(base["end_date"], "2026-09-23")
        self.assertEqual(base["n_readings"], 3304)
        self.assertEqual(base["expected_slots"], 3312)
        self.assertAlmostEqual(base["freeboard_m"]["p50"], 1.047, places=3)

    def test_full_72h_grid_separates_zero_reports_from_no_data(self):
        self.assertEqual(self.replay["total_hours"], 72)
        self.assertEqual(len(self.replay["timeline"]), 72)
        self.assertEqual(self.replay["hours_with_reports"] + self.replay["hours_zero_reports"], 72)
        self.assertEqual(self.replay["hours_zero_reports"], 24)

        no_data_hours = [h for h in self.replay["timeline"] if h["data_status"] == "NO_DATA"]
        self.assertEqual(len(no_data_hours), 1)
        self.assertEqual(no_data_hours[0]["dt"], "2026-09-26")
        self.assertEqual(no_data_hours[0]["hour"], 23)
        self.assertEqual(no_data_hours[0]["risk_tier"], "NO_TELEMETRY")

        zero_rep_normal = [
            h for h in self.replay["timeline"]
            if h["total_reports"] == 0 and h["data_status"] == "NORMAL"
        ]
        self.assertEqual(len(zero_rep_normal), 24)

    def test_tier_summary_has_enough_n_and_overflow_vs_non_overflow(self):
        ts = self.replay["tier_summary"]
        self.assertEqual(sum(v["hours_total"] for v in ts.values()), 72)
        self.assertEqual(ts["CRITICAL_OVERFLOW"]["hours_total"], 40)
        self.assertEqual(ts["CRITICAL_OVERFLOW"]["flood_reports"], 141)
        self.assertEqual(ts["CRITICAL_OVERFLOW"]["total_reports"], 159)
        self.assertTrue(ts["CRITICAL_OVERFLOW"]["has_enough_n"])

        # Low-n tiers must have has_enough_n == False
        self.assertFalse(ts["HIGH_ALERT"]["has_enough_n"])
        self.assertFalse(ts["WATCH"]["has_enough_n"])
        self.assertFalse(ts["NORMAL"]["has_enough_n"])

        cmp_box = self.replay["overflow_vs_non_overflow"]
        self.assertEqual(cmp_box["overflow"]["hours_total"], 40)
        self.assertEqual(cmp_box["non_overflow"]["hours_total"], 31)
        self.assertEqual(cmp_box["non_overflow"]["flood_reports"], 2)
        self.assertEqual(cmp_box["non_overflow"]["total_reports"], 15)
        self.assertFalse(cmp_box["non_overflow"]["has_enough_n"])
        self.assertEqual(cmp_box["excluded_no_telemetry_hours"], 1)
        self.assertEqual(cmp_box["confounding_note"], "แยกผลของระดับน้ำออกจากผลของพายุไม่ได้")

    def test_peak_overflow_computed_dynamically_from_timeline(self):
        peak = self.replay["peak_overflow_hour"]
        valid = [h for h in self.replay["timeline"] if h["min_freeboard_m"] is not None]
        expected_min_fb = min(h["min_freeboard_m"] for h in valid)
        self.assertEqual(peak["min_freeboard_m"], expected_min_fb)
        self.assertEqual(peak["dt"], "2026-09-26")
        self.assertEqual(peak["hour"], 13)

    def test_dev_fixtures_clearly_tagged(self):
        self.assertTrue(self.fixtures["is_synthetic_test_fixture"])
        statuses = {f["data_status"] for f in self.fixtures["fixtures"]}
        self.assertEqual(statuses, {"ANOMALY", "NO_DATA"})

    def test_shared_threshold_boundaries(self):
        self.assertEqual(classify_risk_tier(1.01), "NORMAL")
        self.assertEqual(classify_risk_tier(1.0), "WATCH")
        self.assertEqual(classify_risk_tier(0.51), "WATCH")
        self.assertEqual(classify_risk_tier(0.5), "HIGH_ALERT")
        self.assertEqual(classify_risk_tier(0.01), "HIGH_ALERT")
        self.assertEqual(classify_risk_tier(0.0), "CRITICAL_OVERFLOW")
        self.assertEqual(classify_risk_tier(-0.01), "CRITICAL_OVERFLOW")
        self.assertEqual(classify_risk_tier(None), "NO_TELEMETRY")
        self.assertEqual(classify_risk_tier(1.5, usable_for_freeboard=False), "SUSPECT_DATUM")


if __name__ == "__main__":
    unittest.main()
