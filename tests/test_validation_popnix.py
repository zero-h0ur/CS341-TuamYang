"""
Unit tests for issue #22: POPNIX road sensor and rain validation.
Owner: zero-h0ur

Run: python -X utf8 -m unittest tests.test_validation_popnix -v
Fixtures under tests/fixtures/popnix/ are trimmed copies of real POPNIX
responses (see fixture_note in each file). POPNIX data is public BMA data.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.validation.rules import (FAIL, PASS, WARN, POPNIX_FRAME_N,  # noqa: E402
                                  validate_envelope, validate_popnix_rain,
                                  validate_popnix_roads)

FIXTURES = ROOT / "tests" / "fixtures" / "popnix"
ROADS = FIXTURES / "popnix_roads_2026-10-03.json"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def roads(**changes):
    env = load(ROADS)
    env.update(changes)
    return env


def sensor(env, code):
    return next(r for r in env["data"] if r["code"] == code)


def rules_with(report, severity):
    return {c["rule"] for c in report["checks"] if c["severity"] == severity}


def check(env):
    return validate_popnix_roads(env).to_dict()


class TestPopnixRoadRules(unittest.TestCase):

    def test_real_day_warns_but_does_not_fail(self):
        rep = check(roads())
        self.assertEqual(rep["status"], WARN)
        self.assertEqual(rules_with(rep, FAIL), set())

    def test_stuck_sensor_is_flagged(self):
        rep = check(roads())
        self.assertIn("no_stuck_sensor_day", rules_with(rep, WARN))
        self.assertEqual(rep["record_flags"]["FL.WTL.08"], ["STUCK_DAY"])

    def test_offset_sensor_slg01_is_flagged(self):
        rep = check(roads())
        self.assertIn("no_low_variance_wet_day", rules_with(rep, WARN))
        self.assertEqual(rep["record_flags"]["FL.SLG.01"], ["LOW_VARIANCE_ALLDAY"])

    def test_flat_20_is_censored_water_not_a_stuck_sensor(self):
        rep = check(roads())
        flags = rep["record_flags"]["FL.LKB.10"]
        self.assertIn("PLATEAU_AT_CEILING", flags)
        self.assertIn("DEPTH_CENSORED", flags)
        self.assertNotIn("STUCK_DAY", flags)

    def test_short_flood_at_20_is_censored_only(self):
        rep = check(roads())
        self.assertEqual(rep["record_flags"]["FL.BKA.03"], ["DEPTH_CENSORED"])

    def test_normal_wet_sensor_has_no_flags(self):
        rep = check(roads())
        for code in ("FL.BKA.02", "FL.BKA.04", "FL.BKA.05", "FL.BKA.08"):
            self.assertNotIn(code, rep["record_flags"])

    def test_sensor_without_frames_is_flagged_not_failed(self):
        rep = check(roads())
        self.assertEqual(rep["record_flags"]["TN.BKA.01"], ["NO_FRAMES"])
        self.assertNotIn("frame_coverage", rules_with(rep, WARN))

    def test_low_frame_coverage_warns(self):
        env = roads()
        for r in env["data"][:4]:
            r["values"] = None
        self.assertIn("frame_coverage", rules_with(check(env), WARN))

    def test_null_is_not_zero(self):
        env = roads()
        v = sensor(env, "FL.BKA.05")["values"]
        sensor(env, "FL.BKA.05")["values"] = [None] * 100 + v[100:]
        rep = check(env)
        self.assertIn("MOSTLY_NULL", rep["record_flags"]["FL.BKA.05"])
        self.assertNotIn("depth_non_negative", rules_with(rep, FAIL))

    def test_negative_depth_fails(self):
        env = roads()
        sensor(env, "FL.BKA.02")["values"][50] = -3
        self.assertIn("depth_non_negative", rules_with(check(env), FAIL))

    def test_depth_above_ceiling_warns(self):
        env = roads()
        sensor(env, "FL.BKA.02")["values"][50] = 35
        self.assertIn("depth_within_ceiling", rules_with(check(env), WARN))

    def test_wrong_number_of_slots_fails(self):
        env = roads()
        sensor(env, "FL.BKA.02")["values"].pop()
        self.assertIn("values_length", rules_with(check(env), FAIL))

    def test_frames_must_start_2350_day_before(self):
        env = roads()
        env["frames_meta"]["t0"] = "2026-10-03 00:00:00"
        self.assertIn("frames_start", rules_with(check(env), FAIL))

    def test_frames_step_must_be_10_minutes(self):
        env = roads()
        env["frames_meta"]["step"] = 300
        self.assertIn("frames_step", rules_with(check(env), FAIL))

    def test_duplicate_sensor_fails(self):
        env = roads()
        env["data"].append(copy.deepcopy(sensor(env, "FL.BKA.02")))
        env["record_count"] = len(env["data"])
        self.assertIn("unique_sensor", rules_with(check(env), FAIL))

    def test_backfill_snapshot_status_is_not_applied(self):
        rep = check(roads())
        self.assertIn("snapshot_matches_day", rules_with(rep, WARN))
        self.assertNotIn("OUT_OF_SERVICE", rep["record_flags"].get("FL.BKP.02", []))

    def test_same_day_snapshot_marks_sensor_out_of_service(self):
        env = roads(sensors_snapshot_at_bkk="2026-10-04T00:35:00+07:00",
                    ingested_at_bkk="2026-10-04T00:35:00+07:00")
        rep = check(env)
        self.assertIn("no_sensor_out_of_service", rules_with(rep, WARN))
        self.assertIn("OUT_OF_SERVICE", rep["record_flags"]["FL.BKP.02"])

    def test_batch_before_day_ends_warns(self):
        env = roads(ingested_at_bkk="2026-10-03T18:00:00+07:00")
        self.assertIn("closed_day", rules_with(check(env), WARN))

    def test_bad_service_date_fails(self):
        env = roads(service_date_bkk="03/10/2026")
        self.assertIn("service_date_parseable", rules_with(check(env), FAIL))

    def test_mock_batch_fails(self):
        env = roads(is_mock=True)
        self.assertIn("not_mock", rules_with(check(env), FAIL))

    def test_dispatcher_routes_popnix_roads(self):
        rep = validate_envelope(roads(), water_stations=[], rain_stations=[])
        self.assertEqual(rep["data_type"], "popnix_roads")
        self.assertEqual(rep["record_count"], 11)

    def test_fixture_matches_contract(self):
        env = roads()
        self.assertEqual(env["frames_meta"]["n"], POPNIX_FRAME_N)
        self.assertTrue(all(r["values"] is None or len(r["values"]) == POPNIX_FRAME_N for r in env["data"]))


RAIN = FIXTURES / "popnix_rain_2026-10-01.json"
RAIN_DUP = FIXTURES / "popnix_rain_2026-11-28_duplicates.json"


def rain(path=RAIN, **changes):
    env = load(path)
    env.update(changes)
    return env


def station(env, code):
    return next(r for r in env["data"] if r["code"] == code)


def check_rain(env):
    return validate_popnix_rain(env).to_dict()


class TestPopnixRainRules(unittest.TestCase):

    def test_real_hour_warns_but_does_not_fail(self):
        rep = check_rain(rain())
        self.assertEqual(rep["status"], WARN)
        self.assertEqual(rules_with(rep, FAIL), set())

    def test_old_measurement_is_stale(self):
        rep = check_rain(rain())
        self.assertIn("freshness", rules_with(rep, WARN))
        self.assertEqual(rep["record_flags"]["575572"], ["STALE_RAIN"])

    def test_online_station_without_value_is_missing_not_zero(self):
        rep = check_rain(rain())
        self.assertIn("ONLINE_NO_VALUE", rep["record_flags"]["2072"])
        self.assertNotIn("rain_non_negative", rules_with(rep, FAIL))

    def test_duplicate_gauge_keeps_latest_copy(self):
        rep = check_rain(rain(RAIN_DUP))
        self.assertIn("no_duplicate_site", rules_with(rep, WARN))
        self.assertEqual(rep["record_flags"]["528793"], ["DUPLICATE_SITE"])
        self.assertEqual(rep["record_flags"]["528750"], ["DUPLICATE_SITE"])
        self.assertNotIn("bma:RF.BKA.02", rep["record_flags"])

    def test_bangbua_station_1_is_not_flagged(self):
        rep = check_rain(rain())
        self.assertNotIn("1", rep["record_flags"])

    def test_negative_rain_fails(self):
        env = rain()
        station(env, "1")["r1h"] = -1
        self.assertIn("rain_non_negative", rules_with(check_rain(env), FAIL))

    def test_accumulation_order_warns(self):
        env = rain()
        station(env, "1").update(r1h=12.0, r3h=4.0, r24h=20.0)
        rep = check_rain(env)
        self.assertIn("rain_accumulation_order", rules_with(rep, WARN))
        self.assertIn("INCONSISTENT_ACCUMULATION", rep["record_flags"]["1"])

    def test_extreme_hourly_rain_warns(self):
        env = rain()
        station(env, "1").update(r1h=180.0, r3h=200.0, r24h=210.0)
        self.assertIn("rain_plausible_max", rules_with(check_rain(env), WARN))

    def test_duplicate_station_hour_fails(self):
        env = rain()
        env["data"].append(copy.deepcopy(station(env, "1")))
        env["record_count"] = len(env["data"])
        self.assertIn("unique_station_hour", rules_with(check_rain(env), FAIL))

    def test_hour_outside_service_day_fails(self):
        env = rain()
        station(env, "1")["at_bkk"] = "2026-10-02 00:00"
        self.assertIn("hour_inside_day", rules_with(check_rain(env), FAIL))

    def test_full_day_with_too_few_hours_fails(self):
        env = rain(hours_requested=[f"2026-10-01 {h:02d}:00" for h in range(24)],
                   failed_hours=[f"2026-10-01 {h:02d}:00" for h in range(24) if h != 14])
        rep = check_rain(env)
        self.assertIn("hours_covered", rules_with(rep, FAIL))
        self.assertIn("no_failed_hours", rules_with(rep, WARN))

    def test_dispatcher_routes_popnix_rain(self):
        rep = validate_envelope(rain(), water_stations=[], rain_stations=[])
        self.assertEqual(rep["data_type"], "popnix_rain")


if __name__ == "__main__":
    unittest.main()
