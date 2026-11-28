"""Unit tests for Issue #24 (Anusawari Curated Tables) and Issue #25 (Q1 & Q2 Analysis).

Covers:
- Dense hourly grid completeness (2026-09-29 15:00 to 2026-11-27 23:00 = 1,425 hours)
- Strict data quality agreements:
  * null != 0
  * depth_cm == 20 marked as depth_censored=True and formatted as "≥ 20 ซม." (no average depth columns)
  * sensors_usable reflects 6 active sensors before Oct 29 and 7 after TN.BKA.01 comes online
  * Rain station fallback when primary station "1" is unavailable
  * Event 1 marked start_censored=True and excluded from Q1 duration statistics
  * Episode clustering with > 3 hours gap threshold
  * No complaint text, address, or personal data in curated tables
  * Idempotent deterministic output across reruns
"""

from __future__ import annotations

import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from src.curated.anusawari_analyzer import AnusawariAnalyzer
from src.curated.anusawari_builder import (
    AnusawariCuratedBuilder,
    HOTSPOT_GRID_DEG,
    PUBLIC_DISTANCE_STEP_M,
    _format_depth_display,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestAnusawariCuratedAndAnalysis(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.builder = AnusawariCuratedBuilder(base_dir=PROJECT_ROOT)
        cls.built = cls.builder.build_all(prefer_trusted=False)
        cls.hourly = cls.built["anusawari_hourly"]
        cls.events = cls.built["flood_events"]
        cls.coverage = cls.built["traffy_sensor_coverage"]
        cls.analyzer = AnusawariAnalyzer(
            anusawari_hourly=cls.hourly,
            flood_events=cls.events,
            traffy_sensor_coverage=cls.coverage,
            sensors_meta=cls.builder.anusawari_sensors,
            spatial_comparison=cls.built["spatial_comparison"],
        )
        cls.q1 = cls.analyzer.analyze_q1()
        cls.q2 = cls.analyzer.analyze_q2()

    def test_anusawari_has_7_sensors_in_polygon(self) -> None:
        expected_codes = {
            "FL.BKA.02",
            "FL.BKA.03",
            "FL.BKA.04",
            "FL.BKA.05",
            "FL.BKA.06",
            "FL.BKA.08",
            "TN.BKA.01",
        }
        self.assertEqual(set(self.builder.anusawari_sensors.keys()), expected_codes)

    def test_anusawari_hourly_grid_completeness_and_bounds(self) -> None:
        self.assertEqual(len(self.hourly), 1425)
        self.assertEqual(self.hourly[0]["ts_bkk"], "2026-09-29T15:00:00+07:00")
        self.assertEqual(self.hourly[-1]["ts_bkk"], "2026-11-27T23:00:00+07:00")
        self.assertEqual(self.built["spatial_comparison"]["pip_total_reports"], 1473)

        # Every consecutive row is 1 hour apart (dense grid including hours with no events)
        epochs = [r["timestamp_epoch"] for r in self.hourly]
        for a, b in zip(epochs, epochs[1:]):
            self.assertEqual(b - a, 3600)

    def test_no_average_depth_and_20cm_ceiling_formatted(self) -> None:
        self.assertEqual(_format_depth_display(20.0), "≥ 20 ซม.")
        self.assertEqual(_format_depth_display(10.0), "10 ซม.")
        self.assertIsNone(_format_depth_display(None))

        for r in self.hourly:
            self.assertNotIn("avg_depth_cm", r)
            self.assertNotIn("mean_depth_cm", r)
            if r["max_depth_cm"] is not None and r["max_depth_cm"] >= 20.0:
                self.assertTrue(r["depth_censored"])
                self.assertEqual(r["max_depth_display"], "≥ 20 ซม.")

        # Null is not converted to 0 (2026-09-29 15:00 has 0 usable sensors -> max_depth_cm is None)
        first_row = self.hourly[0]
        self.assertEqual(first_row["sensors_usable"], 0)
        self.assertIsNone(first_row["max_depth_cm"])

    def test_sensors_usable_reflects_tunnel_activation(self) -> None:
        # During the main Sep 30 - Oct 3 event (and up to Oct 18), TN.BKA.01 has no data so sensors_usable == 6
        early_oct = [r for r in self.hourly if "2026-09-30" <= r["dt"] <= "2026-10-18"]
        self.assertTrue(all(r["sensors_usable"] <= 6 for r in early_oct))
        self.assertTrue(all(r["tunnel_depth_cm"] is None for r in early_oct))

        # From 2026-10-29 onwards, TN.BKA.01 reports full days (144 slots/day) so sensors_usable reaches 7
        post_oct29 = [r for r in self.hourly if r["dt"] >= "2026-10-29"]
        self.assertTrue(any(r["sensors_usable"] == 7 for r in post_oct29))
        self.assertTrue(any(r["tunnel_depth_cm"] is not None for r in post_oct29))

    def test_flood_events_count_and_start_censored_first_event(self) -> None:
        self.assertEqual(len(self.events), 18)
        first_ev = self.events[0]
        self.assertEqual(first_ev["event_id"], 1)
        self.assertTrue(first_ev["start_censored"])
        self.assertEqual(first_ev["start_ts_bkk"], "2026-09-29T15:00:00+07:00")
        self.assertEqual(first_ev["end_ts_bkk"], "2026-10-02T18:00:00+07:00")
        self.assertTrue(first_ev["depth_censored"])
        self.assertEqual(first_ev["max_depth_display"], "≥ 20 ซม.")

        # All subsequent events have start_censored == False
        for ev in self.events[1:]:
            self.assertFalse(ev["start_censored"])

        # Event 2 is the Oct 3 rain-driven flood (11:00 - 22:00, 12 hours, canal not overflowing)
        second_ev = self.events[1]
        self.assertEqual(second_ev["start_ts_bkk"], "2026-10-03T11:00:00+07:00")
        self.assertEqual(second_ev["end_ts_bkk"], "2026-10-03T22:00:00+07:00")
        self.assertEqual(second_ev["duration_hours"], 12)
        self.assertFalse(second_ev["canal_overflow_during_event"])

    def test_no_personal_data_or_complaint_text_in_curated_tables(self) -> None:
        forbidden_keys = {"description", "comment", "address", "photo", "photo_url", "phone", "name", "user"}
        for table in (self.hourly, self.events, self.coverage):
            for row in table:
                self.assertTrue(forbidden_keys.isdisjoint(row.keys()))
        private_coverage_keys = {"ticket_id", "reported_at_bkk", "timestamp_epoch", "latitude", "longitude"}
        for row in self.coverage:
            self.assertTrue(private_coverage_keys.isdisjoint(row))
            self.assertLessEqual(row["report_date_bkk"], "2026-11-27")
            for coord in (row["grid_latitude"], row["grid_longitude"]):
                self.assertAlmostEqual(coord, round(coord / HOTSPOT_GRID_DEG) * HOTSPOT_GRID_DEG)
            self.assertEqual(row["nearest_sensor_dist_m"] % PUBLIC_DISTANCE_STEP_M, 0)

    def test_q1_excludes_start_censored_from_duration_stats(self) -> None:
        ev_sum = self.q1["flood_events_summary"]
        self.assertEqual(ev_sum["total_events_detected"], 18)
        self.assertEqual(ev_sum["excluded_start_censored_count"], 1)
        self.assertEqual(ev_sum["uncensored_events_count"], 17)
        # Max uncensored duration is Event 2 (12 hours), NOT Event 1 (76 hours)
        self.assertEqual(ev_sum["uncensored_duration_hours_stats"]["max"], 12.0)
        deep = self.q1["rain_hours_comparison_by_road_depth"]["rain_and_road_at_ceiling_ge_20cm"]
        self.assertEqual((deep["hours_count"], deep["canal_overflow_hours"], deep["r1h_mm"]["median"]), (38, 30, 0.4))

    def test_q2_metrics_and_oct14_16_case_study(self) -> None:
        self.assertEqual(self.q2["total_flood_complaints_evaluated_pip"], 543)
        case_study = self.q2["case_study_oct14_16"]
        oct_breakdown = {
            d["dt"]: d for d in case_study["daily_breakdown"]
        }
        self.assertEqual([d["traffy_flood_reports_pip"] for d in oct_breakdown.values()], [49, 52, 50])
        self.assertEqual(case_study["total_flood_reports_pip"], 151)
        self.assertEqual(case_study["sensor_wet_hours"], 2)
        self.assertEqual(oct_breakdown["2026-10-14"]["sensor_wet_hours"], 0)
        self.assertEqual(oct_breakdown["2026-10-15"]["sensor_wet_hours"], 2)
        self.assertEqual(oct_breakdown["2026-10-16"]["sensor_wet_hours"], 0)
        self.assertEqual(oct_breakdown["2026-10-14"]["traffy_flood_reports_address"], 47)
        self.assertEqual(oct_breakdown["2026-10-15"]["traffy_flood_reports_address"], 48)
        self.assertEqual(oct_breakdown["2026-10-16"]["traffy_flood_reports_address"], 45)

        hotspots = self.q2["recommended_sensor_hotspots_beyond_500m"]
        self.assertGreaterEqual(len(hotspots), 4)
        for hs in hotspots:
            self.assertGreaterEqual(hs["flood_complaints_count"], 3)
            self.assertIn(hs["nearest_existing_sensor_code"], self.builder.anusawari_sensors)
            self.assertNotIn("area_label_th", hs)

    def test_idempotent_rerun_and_chart_generation(self) -> None:
        built_again = self.builder.build_all(prefer_trusted=False)
        self.assertEqual(self.built["anusawari_hourly"], built_again["anusawari_hourly"])
        self.assertEqual(self.built["flood_events"], built_again["flood_events"])
        self.assertEqual(self.built["traffy_sensor_coverage"], built_again["traffy_sensor_coverage"])

        with tempfile.TemporaryDirectory() as tmp:
            charts = self.analyzer.generate_all_charts(Path(tmp), self.q1, self.q2)
            self.assertEqual(len(charts), 4)
            for path in charts.values():
                self.assertTrue(path.exists())
                content = path.read_text(encoding="utf-8")
                self.assertTrue(content.startswith("<svg"))
                ET.parse(path)
                self.assertTrue("≥ 20 ซม." in content or "Q2:" in content)
            self.assertIn(
                self.q2["case_study_oct14_16"]["description"],
                charts["fig3_q2_daily_sensor_vs_traffy_oct"].read_text(encoding="utf-8"),
            )
            self.assertNotIn('r="2.6"', charts["fig4_q2_sensor_coverage_hotspots_map"].read_text(encoding="utf-8"))

    def test_synthetic_fixture_build_and_ci_fallback(self) -> None:
        """Verify builder works on synthetic trusted/ fixtures and falls back to committed curated tables."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            # 1. Test clean CI fallback when data/trusted/popnix_roads is absent
            b_fallback = AnusawariCuratedBuilder(
                base_dir=PROJECT_ROOT,
                reference_dir=PROJECT_ROOT / "reference",
                data_dir=tmp_root / "empty_data",
                output_dir=PROJECT_ROOT / "data" / "curated",
            )
            fb_res = b_fallback.build_all()
            self.assertEqual(fb_res["input_source"], "snapshot")
            self.assertEqual(len(fb_res["anusawari_hourly"]), 1425)
            self.assertEqual(len(fb_res["flood_events"]), 18)
            self.assertEqual(len(fb_res["traffy_sensor_coverage"]), 543)

            # 2. Test synthetic trusted/ build across a 10-hour window with 2 wet episodes separated by >3h
            t_roads = tmp_root / "data" / "trusted" / "popnix_roads" / "dt=2026-10-03"
            t_rain = tmp_root / "data" / "trusted" / "popnix_rain" / "dt=2026-10-03"
            t_roads.mkdir(parents=True, exist_ok=True)
            t_rain.mkdir(parents=True, exist_ok=True)

            # Episode A at hour 11 (20 cm ceiling), dry hours 12..15 (4h gap > 3h), Episode B at hour 16 (10 cm)
            road_lines = [
                json.dumps({
                    "code": "FL.BKA.03",
                    "ts_bkk": "2026-10-03T11:00:00+07:00",
                    "timestamp_epoch": 1790996400,
                    "depth_cm": 20.0,
                    "depth_censored": True,
                    "usable": True,
                    "validation_flags": ["DEPTH_CENSORED"],
                }),
                json.dumps({
                    "code": "FL.BKA.03",
                    "ts_bkk": "2026-10-03T16:00:00+07:00",
                    "timestamp_epoch": 1791014400,
                    "depth_cm": 10.0,
                    "depth_censored": False,
                    "usable": True,
                    "validation_flags": [],
                }),
            ]
            (t_roads / "roads.jsonl").write_text("\n".join(road_lines) + "\n", encoding="utf-8")

            b_syn = AnusawariCuratedBuilder(
                base_dir=PROJECT_ROOT,
                reference_dir=PROJECT_ROOT / "reference",
                data_dir=tmp_root / "data",
                output_dir=tmp_root / "data" / "curated",
            )
            syn_res = b_syn.build_all(
                start_ts_bkk="2026-10-03 10:00",
                end_ts_bkk="2026-10-03 17:00",
            )
            self.assertEqual(len(syn_res["anusawari_hourly"]), 8)
            self.assertEqual(len(syn_res["flood_events"]), 2)
            self.assertTrue(syn_res["flood_events"][0]["depth_censored"])
            self.assertEqual(syn_res["flood_events"][0]["max_depth_display"], "≥ 20 ซม.")
            self.assertFalse(syn_res["flood_events"][0]["start_censored"])


if __name__ == "__main__":
    unittest.main()
