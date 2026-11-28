"""
Unit tests for issue #22: POPNIX road sensor and rain validation.
Owner: zero-h0ur

Run: python -X utf8 -m unittest tests.test_validation_popnix -v
Fixtures under tests/fixtures/popnix/ are trimmed copies of real POPNIX
responses (see fixture_note in each file). POPNIX data is public BMA data.
"""

import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.storage import LocalStorageDriver  # noqa: E402
from src.validation import pipeline  # noqa: E402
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
        self.assertEqual(rep["record_flags"]["575572@2026-10-01 14:00"], ["STALE_RAIN"])

    def test_online_station_without_value_is_missing_not_zero(self):
        rep = check_rain(rain())
        self.assertIn("ONLINE_NO_VALUE", rep["record_flags"]["2072@2026-10-01 14:00"])
        self.assertNotIn("rain_non_negative", rules_with(rep, FAIL))

    def test_duplicate_gauge_keeps_latest_copy(self):
        rep = check_rain(rain(RAIN_DUP))
        self.assertIn("no_duplicate_site", rules_with(rep, WARN))
        self.assertEqual(rep["record_flags"]["528793@2026-11-28 16:00"], ["DUPLICATE_SITE"])
        self.assertEqual(rep["record_flags"]["528750@2026-11-28 16:00"], ["DUPLICATE_SITE"])
        self.assertNotIn("bma:RF.BKA.02@2026-11-28 16:00", rep["record_flags"])

    def test_bangbua_station_1_is_not_flagged(self):
        rep = check_rain(rain())
        self.assertNotIn("1@2026-10-01 14:00", rep["record_flags"])

    def test_negative_rain_fails(self):
        env = rain()
        station(env, "1")["r1h"] = -1
        self.assertIn("rain_non_negative", rules_with(check_rain(env), FAIL))

    def test_accumulation_order_warns(self):
        env = rain()
        station(env, "1").update(r1h=12.0, r3h=4.0, r24h=20.0)
        rep = check_rain(env)
        self.assertIn("rain_accumulation_order", rules_with(rep, WARN))
        self.assertIn("INCONSISTENT_ACCUMULATION", rep["record_flags"]["1@2026-10-01 14:00"])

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

    def test_measurement_after_requested_hour_is_excluded(self):
        env = rain()
        station(env, "1")["measured_at"] = "2026-10-01 15:30:00"
        rep = check_rain(env)
        self.assertIn("no_future_readings", rules_with(rep, WARN))
        self.assertNotIn("no_future_readings", rules_with(rep, FAIL))
        self.assertEqual(rep["record_flags"]["1@2026-10-01 14:00"], ["FUTURE_READING"])

    def test_flags_are_per_hour_not_per_station(self):
        env = rain()
        late = copy.deepcopy(station(env, "575572"))
        late.update(at_bkk="2026-10-01 15:00", measured_at="2026-10-01 15:00:00")
        env["data"].append(late)
        env["record_count"] = len(env["data"])
        env["hours_requested"].append("2026-10-01 15:00")
        flags = check_rain(env)["record_flags"]
        self.assertIn("575572@2026-10-01 14:00", flags)
        self.assertNotIn("575572@2026-10-01 15:00", flags)

    def test_dispatcher_routes_popnix_rain(self):
        rep = validate_envelope(rain(), water_stations=[], rain_stations=[])
        self.assertEqual(rep["data_type"], "popnix_rain")


class TestPopnixPipeline(unittest.TestCase):
    """Same steps as the state machine, on local storage in a temp dir."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="popnix-pipeline-")
        self.storage = LocalStorageDriver(Path(self.tmp))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, fixture, kind):
        env = load(fixture)
        key = f"incoming/popnix/dt={env['service_date_bkk']}/popnix_{kind}_{env['batch_id']}.json"
        self.storage.save_json(key, env)
        return key, env

    def rows(self, res):
        text = (Path(self.tmp) / res["trusted_key"]).read_text(encoding="utf-8")
        return [json.loads(line) for line in text.split("\n") if line.strip()]

    def test_check_parses_popnix_keys(self):
        key, env = self.put(ROADS, "roads")
        batch = pipeline.check_batch({"bucket": "local", "key": key}, self.storage)
        self.assertEqual((batch["dataset"], batch["dt"], batch["batch_id"]),
                         ("popnix_roads", "2026-10-03", env["batch_id"]))

    def test_roads_published_as_sensor_by_10_min_rows(self):
        key, _ = self.put(ROADS, "roads")
        res = pipeline.run_local(key, base_dir=self.tmp)
        self.assertEqual(res["final_state"], "Published")
        self.assertEqual(res["trusted_key"], "trusted/popnix_roads/dt=2026-10-03/popnix_roads_2026-10-03.jsonl")
        rows = self.rows(res)
        self.assertEqual(len(rows), 9 * (POPNIX_FRAME_N - 1))   # 2 sensors have no frames
        first = rows[0]
        self.assertEqual(first["ts_bkk"], "2026-10-03T00:00:00+07:00")
        self.assertEqual(rows[POPNIX_FRAME_N - 2]["ts_bkk"], "2026-10-03T23:50:00+07:00")

    def test_excluded_sensors_are_kept_but_not_usable(self):
        key, _ = self.put(ROADS, "roads")
        rows = self.rows(pipeline.run_local(key, base_dir=self.tmp))
        usable = {r["code"]: r["usable"] for r in rows}
        self.assertFalse(usable["FL.SLG.01"])
        self.assertFalse(usable["FL.WTL.08"])
        self.assertTrue(usable["FL.LKB.10"])          # flat 20 is censored water, still usable
        self.assertTrue(usable["FL.BKA.05"])
        censored = [r for r in rows if r["code"] == "FL.LKB.10"]
        self.assertTrue(all(r["depth_censored"] for r in censored))

    def test_null_depth_stays_null_in_trusted(self):
        env = load(ROADS)
        sensor(env, "FL.BKA.05")["values"][10] = None
        key = f"incoming/popnix/dt=2026-10-03/popnix_roads_{env['batch_id']}.json"
        self.storage.save_json(key, env)
        rows = self.rows(pipeline.run_local(key, base_dir=self.tmp))
        bka05 = [r for r in rows if r["code"] == "FL.BKA.05"]
        self.assertIsNone(bka05[9]["depth_cm"])
        self.assertFalse(bka05[9]["depth_censored"])

    def test_rain_duplicates_are_kept_but_not_usable(self):
        key, _ = self.put(RAIN_DUP, "rain")
        res = pipeline.run_local(key, base_dir=self.tmp)
        self.assertEqual(res["final_state"], "Published")
        usable = {r["code"]: r["usable"] for r in self.rows(res)}
        self.assertFalse(usable["528793"])
        self.assertTrue(usable["bma:RF.BKA.02"])
        self.assertTrue(usable["1"])

    def test_replay_is_skipped(self):
        key, _ = self.put(RAIN, "rain")
        self.assertEqual(pipeline.run_local(key, base_dir=self.tmp)["final_state"], "Published")
        self.assertEqual(pipeline.run_local(key, base_dir=self.tmp)["final_state"], "Skipped")

    def test_rain_file_named_as_roads_is_quarantined(self):
        env = load(RAIN)
        key = "incoming/popnix/dt=2026-10-01/popnix_roads_pn-ro-20261001-d4e5f6.json"
        self.storage.save_json(key, env)
        res = pipeline.run_local(key, base_dir=self.tmp)
        self.assertEqual(res["final_state"], "BatchQuarantined")
        self.assertIn("key_matches_data_type", res["failures"])
        self.assertTrue((Path(self.tmp) / res["quarantine_key"]).exists())


if __name__ == "__main__":
    unittest.main()
