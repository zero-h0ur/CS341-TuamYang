"""Unit tests for static web data export (config/study_scope.json -> web/public/data/)."""

import json
import tempfile
import unittest
from pathlib import Path

from datetime import datetime, timedelta, timezone
from scripts.export_web_data import export_monthly_data, export_web_data
from scripts.run_anusawari_curated import live_start_ts_bkk, resolve_end_ts_bkk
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
        cls.replay_w2 = json.loads(cls.paths["replay_w2"].read_text(encoding="utf-8"))
        cls.comparison = json.loads(cls.paths["comparison"].read_text(encoding="utf-8"))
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
        self.assertIn("อยู่ติดแนวแขวงอนุสาวรีย์", self.meta["scope"]["station_location_note"])
        self.assertIn("เสนานิคม", self.meta["scope"]["station_location_note"])
        self.assertNotIn("อยู่ในแขวงอนุสาวรีย์", self.meta["scope"]["station_location_note"])
        self.assertNotIn("คนละพายุ", self.meta["scope"]["window_comparison_note"])
        self.assertEqual(len(self.meta["event_windows"]), 2)

    def test_station_completeness_road_sensors_and_baseline(self):
        self.assertEqual(self.station["api_station_id"], 1)
        self.assertFalse(self.station["is_inside_khwaeng"])
        self.assertEqual(self.station["boundary_distance_m"], 14)

        codes = [s["sensor_code"] for s in self.station["road_sensors"]]
        self.assertEqual(
            codes,
            ["FL.BKA.02", "FL.BKA.03", "FL.BKA.04", "FL.BKA.05", "FL.BKA.06", "FL.BKA.08"],
        )
        self.assertNotIn("TN.BKA.01", codes)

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

    def test_w1_72h_grid_rain_07_07_buckets_and_reconciliation(self):
        self.assertEqual(self.replay["total_hours"], 72)
        self.assertEqual(len(self.replay["timeline"]), 72)
        self.assertEqual(self.replay["hours_with_reports"] + self.replay["hours_zero_reports"], 72)
        self.assertEqual(self.replay["hours_zero_reports"], 24)

        # Rain buckets must be aligned to 07:00-07:00 hydrological day
        buckets = {b["bucket_date"]: b for b in self.replay["rain_buckets_07_07"]}
        self.assertEqual(buckets["2026-09-23"]["start_index"], 0)
        self.assertEqual(buckets["2026-09-23"]["end_index"], 6)
        self.assertEqual(buckets["2026-09-24"]["start_index"], 7)
        self.assertEqual(buckets["2026-09-24"]["end_index"], 30)
        self.assertAlmostEqual(buckets["2026-09-24"]["rainfall_mm"], 1.4, places=1)
        self.assertAlmostEqual(buckets["2026-09-25"]["rainfall_mm"], 230.2, places=1)

        rec = self.replay["reconciliation"]
        self.assertEqual(rec["overflow_flood"] + rec["non_overflow_flood"] + rec["no_telemetry_flood"], rec["total_flood"])
        self.assertEqual(rec["total_flood"], 145)

        no_data_hours = [h for h in self.replay["timeline"] if h["data_status"] == "NO_DATA"]
        self.assertEqual(len(no_data_hours), 1)
        self.assertEqual(no_data_hours[0]["dt"], "2026-09-26")
        self.assertEqual(no_data_hours[0]["hour"], 23)
        self.assertEqual(no_data_hours[0]["risk_tier"], "NO_TELEMETRY")

    def test_w2_96h_grid_road_sensors_censored_and_oct3(self):
        self.assertEqual(self.replay_w2["total_hours"], 96)
        self.assertEqual(len(self.replay_w2["timeline"]), 96)
        self.assertEqual(self.replay_w2["hours_road_10cm"], 79)

        cmp_w2 = self.replay_w2["overflow_vs_non_overflow"]
        self.assertEqual(cmp_w2["overflow"]["hours_total"], 42)
        self.assertEqual(cmp_w2["overflow"]["flood_reports"], 36)
        self.assertEqual(cmp_w2["overflow"]["total_reports"], 63)
        self.assertAlmostEqual(cmp_w2["overflow"]["flood_ratio_pct"], 57.14, places=2)
        self.assertEqual(cmp_w2["non_overflow"]["hours_total"], 54)
        self.assertEqual(cmp_w2["non_overflow"]["flood_reports"], 52)
        self.assertEqual(cmp_w2["non_overflow"]["total_reports"], 89)
        self.assertAlmostEqual(cmp_w2["non_overflow"]["flood_ratio_pct"], 58.43, places=2)

        oct3 = self.replay_w2["oct3_summary"]
        self.assertTrue(oct3["canal_always_below_bank"])
        self.assertEqual(oct3["road_10cm_hours"], 12)
        self.assertEqual(oct3["closest_freeboard_cm_int"], 8)

        # Censored road depth must always display >= 20 cm
        for h in self.replay_w2["timeline"]:
            if h["road_depth_censored"]:
                self.assertEqual(h["max_road_depth_display"], "≥ 20 ซม.")
            self.assertNotIn("TN.BKA.01", h["wet_sensor_codes"])

        # POPNIX impact summary (rate per hour, no '92%' / 'พลาด')
        pi = self.replay_w2["popnix_impact_summary"]
        self.assertEqual(pi["quadrants"]["road_only_below_bank"]["hours"], 37)
        self.assertAlmostEqual(pi["quadrants"]["road_only_below_bank"]["flood_per_hour"], 1.2, places=1)
        self.assertEqual(pi["quadrants"]["both_canal_and_road"]["hours"], 42)
        self.assertAlmostEqual(pi["quadrants"]["both_canal_and_road"]["flood_per_hour"], 0.9, places=1)
        self.assertEqual(pi["quadrants"]["neither"]["hours"], 17)
        self.assertAlmostEqual(pi["quadrants"]["neither"]["flood_per_hour"], 0.4, places=1)
        self.assertEqual(pi["censored_20cm_hours"], 59)
        self.assertNotIn("92%", pi["headline_th"])
        self.assertNotIn("พลาด", pi["headline_th"])

        # Real TH100502 boundary polygon exported in khwaeng_map
        self.assertGreater(len(self.kmap["boundary_polygon"]), 20)

        # Canal-side hypothetical house floor thresholds exported in comparison
        floors = self.comparison["home_summary_metrics"]["canal_house_thresholds"]
        self.assertEqual(len(floors["sep24_26"]), 3)
        self.assertEqual(len(floors["sep30_oct03"]), 3)

    def test_monthly_archive_and_end_ts_resolver(self):
        self.assertIn("monthly_index", self.paths)
        idx = json.loads(self.paths["monthly_index"].read_text(encoding="utf-8"))
        month_ids = [m["id"] for m in idx["months"]]
        self.assertIn("2026-10", month_ids)
        self.assertIn("2026-11", month_ids)
        # 29-30 Sep holds the start of the main event, so a short month is still exported
        sep = next(m for m in idx["months"] if m["id"] == "2026-09")
        self.assertEqual((sep["total_days"], sep["total_hours"]), (2, 33))
        self.assertEqual(idx["default_month_id"], month_ids[0])

        oct_doc = json.loads(self.paths["monthly_2026-10"].read_text(encoding="utf-8"))
        self.assertEqual(oct_doc["total_days"], 31)
        self.assertEqual(oct_doc["total_hours"], 744)
        self.assertGreaterEqual(len(oct_doc["highlight_days"]), 5)
        self.assertIn("traffy_available", oct_doc["daily_summary"][0])

        # Verify monthly_house_impact respects physical guard (overflow_hours == 18 in Oct, 0 in Nov)
        oct_imp = oct_doc["monthly_house_impact"]
        self.assertEqual(oct_imp["overflow_hours"], 18)
        self.assertEqual(oct_imp["peak_canal_hour"]["label_th"], "1 ต.ค. 19:00")
        by_floor = {p["floor_above_bank_cm"]: p for p in oct_imp["house_profiles"]}
        self.assertEqual(by_floor[0]["hours_entered"], 18)
        self.assertEqual(by_floor[0]["max_depth_in_house_cm"], 18)
        self.assertIn("พรมปูพื้น / ของวางบนพื้น", by_floor[0]["items_reached"])
        self.assertEqual(by_floor[20]["hours_entered"], 0)

        nov_doc = json.loads(self.paths["monthly_2026-11"].read_text(encoding="utf-8"))
        self.assertEqual(nov_doc["monthly_house_impact"]["overflow_hours"], 0)

        # Verify --end resolver behavior
        bkk = timezone(timedelta(hours=7))
        fake_now = datetime(2026, 12, 1, 9, 0, tzinfo=bkk)
        self.assertEqual(resolve_end_ts_bkk(None, "auto", True, now_bkk=fake_now), "2026-11-30 23:00")
        self.assertEqual(resolve_end_ts_bkk("2026-11-29", "auto", True, now_bkk=fake_now), "2026-11-29 23:00")
        self.assertEqual(resolve_end_ts_bkk("2026-11-29", "snapshot", True, now_bkk=fake_now), "2026-11-27 23:00")

    def test_comparison_no_combined_row_and_continuity_audit(self):
        self.assertFalse(self.comparison["has_combined_row"])
        self.assertEqual(len(self.comparison["windows"]), 2)
        self.assertIn("คนละช่วงเวลา", self.comparison["diff_note_th"])
        self.assertNotIn("คนละพายุ", self.comparison["diff_note_th"])

        audit = self.comparison["continuity_audit"]
        self.assertEqual(audit["hours_below_bank"], 0)
        self.assertEqual(audit["hours_missing_data"], 1)
        self.assertFalse(audit["is_strictly_continuous"])
        self.assertEqual(audit["w2_opening_phrase"], "น้ำถึงริมตลิ่งอยู่แล้วตั้งแต่ต้นช่วง")
        self.assertNotIn("ต่อเนื่อง", audit["w2_opening_phrase"])

        hm = self.comparison["home_summary_metrics"]
        self.assertEqual(hm["flood_total"], 145)
        self.assertEqual(hm["overflow_hours"], 42)
        self.assertEqual(hm["oct3_road_hours"], 12)
        self.assertEqual(hm["n_below_w1"], 15)
        self.assertAlmostEqual(hm["pct_over_w2"], 57.14, places=2)
        self.assertAlmostEqual(hm["pct_below_w2"], 58.43, places=2)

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



class TestMonthlyLiveMerge(unittest.TestCase):
    """Hours built by `run_anusawari_curated.py --live` extend the web archive without touching the snapshot."""

    def test_live_window_starts_after_study_window(self):
        self.assertEqual(live_start_ts_bkk(), "2026-11-28 00:00")

    def test_live_rows_are_appended_and_snapshot_wins_on_overlap(self):
        root = Path(__file__).resolve().parent.parent
        snapshot = root / "data" / "curated" / "anusawari_hourly" / "anusawari_hourly.jsonl"
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            snap_dir = proj / "data" / "curated" / "anusawari_hourly"
            live_dir = proj / "data" / "curated_live" / "anusawari_hourly"
            snap_dir.mkdir(parents=True)
            live_dir.mkdir(parents=True)
            (snap_dir / "anusawari_hourly.jsonl").write_text(snapshot.read_text(encoding="utf-8"), encoding="utf-8")
            live = [{"dt": "2026-11-28", "hour": h, "ts_bkk": f"2026-11-28T{h:02d}:00:00+07:00",
                     "min_freeboard_m": 0.9, "road_sensors_usable": 6, "traffy_available": False,
                     "total_reports": 0, "flood_reports": 0} for h in range(24)]
            # an overlapping hour must not replace the snapshot value
            live.append({"dt": "2026-11-27", "hour": 23, "ts_bkk": "2026-11-27T23:00:00+07:00",
                         "min_freeboard_m": -9.0, "road_sensors_usable": 6})
            (live_dir / "anusawari_hourly.jsonl").write_text(
                "".join(json.dumps(r) + "\n" for r in live), encoding="utf-8")

            paths = export_monthly_data(proj, proj / "out", 2.2, "2026-11-29T09:00:00+07:00")
            idx = json.loads(paths["monthly_index"].read_text(encoding="utf-8"))
            nov = json.loads(paths["monthly_2026-11"].read_text(encoding="utf-8"))

        self.assertEqual(idx["latest_hour_bkk"], "2026-11-28T23:00:00+07:00")
        self.assertEqual(nov["total_hours"], 648 + 24)
        last_snapshot_hour = next(h for h in nov["timeline"] if h["dt"] == "2026-11-27" and h["hour"] == 23)
        self.assertNotEqual(last_snapshot_hour["min_freeboard_m"], -9.0)
        self.assertFalse(next(d for d in nov["daily_summary"] if d["dt"] == "2026-11-28")["traffy_available"])

if __name__ == "__main__":
    unittest.main()
