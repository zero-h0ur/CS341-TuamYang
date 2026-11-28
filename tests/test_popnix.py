"""Fixture-based unit tests for POPNIX client and daily batch ingestion (Issue #21).

No real network calls are made; all HTTP responses come from tests/fixtures/popnix_raw_*.json.
"""

from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

from config.popnix import ATTRIBUTION_RAIN, ATTRIBUTION_ROADS
from src.ingest_popnix import (ingest_rain_day, ingest_roads_day, lambda_handler,
                               run_backfill, yesterday_bkk)
from src.popnix_client import PopnixAPIError, PopnixClient
from src.storage import LocalStorageDriver

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RAW_ROADS_BYTES = (FIXTURES / "popnix_raw_roads.json").read_bytes()
RAW_FRAMES_BYTES = (FIXTURES / "popnix_raw_frames.json").read_bytes()
RAW_RAIN_BYTES = (FIXTURES / "popnix_raw_rain.json").read_bytes()

BKK = timezone(timedelta(hours=7))
UTC = timezone.utc


class FakeHTTPResponse:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeClock:
    def __init__(self):
        self.t = 100.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.t

    def sleep(self, sec: float) -> None:
        self.sleeps.append(sec)
        self.t += sec


class TestPopnixClient(unittest.TestCase):
    def test_enforces_min_1s_rate_limit(self):
        clock = FakeClock()

        def opener(req, timeout=30):
            clock.t += 0.1  # fast response
            return FakeHTTPResponse(RAW_ROADS_BYTES)

        client = PopnixClient(min_interval_sec=1.0, sleep=clock.sleep, monotonic=clock.monotonic, opener=opener)
        client.fetch_roads_snapshot()
        client.fetch_roads_snapshot()
        client.fetch_roads_snapshot()

        self.assertEqual(len(clock.sleeps), 2)
        for s in clock.sleeps:
            self.assertGreaterEqual(s, 0.89)

    def test_retry_on_500_and_429_with_retry_after(self):
        clock = FakeClock()
        calls = {"n": 0}

        def opener(req, timeout=30):
            calls["n"] += 1
            if calls["n"] == 1:
                raise HTTPError(req.full_url, 500, "Server Error", Message(), io.BytesIO(b"err"))
            if calls["n"] == 2:
                hdrs = Message()
                hdrs["Retry-After"] = "3"
                raise HTTPError(req.full_url, 429, "Too Many Requests", hdrs, io.BytesIO(b"slow"))
            return FakeHTTPResponse(RAW_ROADS_BYTES)

        client = PopnixClient(retries=3, min_interval_sec=1.0, sleep=clock.sleep, monotonic=clock.monotonic, opener=opener)
        resp = client.fetch_roads_snapshot()
        self.assertEqual(calls["n"], 3)
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.raw_bytes, RAW_ROADS_BYTES)
        # Expect backoff of 1.0s (2**0) and 3.0s (Retry-After)
        self.assertIn(1.0, clock.sleeps)
        self.assertIn(3.0, clock.sleeps)

    def test_fail_fast_on_404_without_retry(self):
        clock = FakeClock()
        calls = {"n": 0}

        def opener(req, timeout=30):
            calls["n"] += 1
            raise HTTPError(req.full_url, 404, "Not Found", Message(), io.BytesIO(b"missing"))

        client = PopnixClient(retries=3, min_interval_sec=1.0, sleep=clock.sleep, monotonic=clock.monotonic, opener=opener)
        with self.assertRaises(PopnixAPIError):
            client.fetch_roads_snapshot()
        self.assertEqual(calls["n"], 1)

    def test_exhausts_retries_on_network_error(self):
        clock = FakeClock()
        calls = {"n": 0}

        def opener(req, timeout=30):
            calls["n"] += 1
            raise URLError("connection reset")

        client = PopnixClient(retries=2, min_interval_sec=1.0, sleep=clock.sleep, monotonic=clock.monotonic, opener=opener)
        with self.assertRaises(PopnixAPIError):
            client.fetch_roads_snapshot()
        self.assertEqual(calls["n"], 3)


class TestPopnixIngestion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = LocalStorageDriver(base_dir=Path(self.tmp.name))
        self.clock = FakeClock()
        self.request_urls: list[str] = []

    def tearDown(self):
        self.tmp.cleanup()

    def _make_client(self, fail_hours: set[str] | None = None) -> PopnixClient:
        fail_hours = fail_hours or set()

        def opener(req, timeout=30):
            url = req.full_url
            self.request_urls.append(url)
            if "api_roads.php?frames=1" in url:
                return FakeHTTPResponse(RAW_FRAMES_BYTES)
            if "api_roads.php" in url:
                return FakeHTTPResponse(RAW_ROADS_BYTES)
            if "api_rain.php" in url:
                at_val = (parse_qs(urlparse(url).query).get("at") or [""])[0]
                if at_val in fail_hours:
                    raise URLError(f"simulated failure for {at_val}")
                return FakeHTTPResponse(RAW_RAIN_BYTES)
            raise AssertionError(f"Unexpected URL: {url}")

        return PopnixClient(
            retries=1, min_interval_sec=1.0,
            sleep=self.clock.sleep, monotonic=self.clock.monotonic, opener=opener,
        )

    def test_ingest_roads_envelope_contract_and_raw_bytes(self):
        client = self._make_client()
        fixed_now = datetime(2026, 11, 28, 9, 30, 0, tzinfo=UTC)
        res = ingest_roads_day("2026-10-03", client, self.storage, now_fn=lambda: fixed_now)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertRegex(res["batch_id"], r"^pn-ro-20261003-[0-9a-f]{6}$")
        self.assertTrue(res["incoming_key"].startswith("incoming/popnix/dt=2026-10-03/popnix_roads_pn-ro-20261003-"))

        # Verify unmodified raw bytes archived
        snap_path = Path(self.tmp.name) / res["raw_keys"][0]
        frames_path = Path(self.tmp.name) / res["raw_keys"][1]
        self.assertEqual(snap_path.read_bytes(), RAW_ROADS_BYTES)
        self.assertEqual(frames_path.read_bytes(), RAW_FRAMES_BYTES)

        # Verify PR #31 envelope contract
        env = self.storage.load_json(res["incoming_key"])
        self.assertEqual(env["envelope_version"], "1.0")
        self.assertEqual(env["data_type"], "popnix_roads")
        self.assertFalse(env["is_mock"])
        self.assertEqual(env["service_date_bkk"], "2026-10-03")
        self.assertEqual(env["attribution"], ATTRIBUTION_ROADS)
        self.assertEqual(env["frames_meta"], {"step": 600, "t0": "2026-10-02 23:50:00", "n": 145})
        self.assertIn("sensors_snapshot_at_bkk", env)
        # Union of 2 snapshot sensors + 1 extra frames-only sensor = 3
        self.assertEqual(env["record_count"], 3)
        by_code = {r["code"]: r for r in env["data"]}
        self.assertEqual(len(by_code["FL.BKA.02"]["values"]), 145)
        self.assertIsNone(by_code["TN.BKA.01"]["values"])  # NO_FRAMES preserved as None
        self.assertEqual(len(by_code["FL.EXTRA.99"]["values"]), 145)
        for req_field in ("code", "lat", "lng", "level", "msg_fail", "values"):
            self.assertIn(req_field, by_code["FL.EXTRA.99"])

    def test_ingest_rain_envelope_contract_24_hours(self):
        client = self._make_client()
        fixed_now = datetime(2026, 11, 28, 9, 30, 0, tzinfo=UTC)
        res = ingest_rain_day("2026-10-01", client, self.storage, now_fn=lambda: fixed_now)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertRegex(res["batch_id"], r"^pn-ra-20261001-[0-9a-f]{6}$")
        self.assertEqual(len(res["raw_keys"]), 24)
        self.assertEqual((Path(self.tmp.name) / res["raw_keys"][0]).read_bytes(), RAW_RAIN_BYTES)

        env = self.storage.load_json(res["incoming_key"])
        self.assertEqual(env["envelope_version"], "1.0")
        self.assertEqual(env["data_type"], "popnix_rain")
        self.assertFalse(env["is_mock"])
        self.assertEqual(env["service_date_bkk"], "2026-10-01")
        self.assertEqual(env["attribution"], ATTRIBUTION_RAIN)
        self.assertEqual(len(env["hours_requested"]), 24)
        self.assertEqual(env["failed_hours"], [])
        self.assertEqual(env["record_count"], 48)  # 24 hours x 2 stations
        first = env["data"][0]
        for req_field in ("at_bkk", "code", "lat", "lng", "measured_at", "r1h", "r3h", "r24h", "online"):
            self.assertIn(req_field, first)

    def test_rain_ongoing_today_requests_only_elapsed_hours(self):
        client = self._make_client()
        # 2026-11-28 16:30 BKK == 2026-11-28 09:30 UTC -> hours 00:00..16:00 (17 hours)
        fixed_now = datetime(2026, 11, 28, 9, 30, 0, tzinfo=UTC)
        res = ingest_rain_day("2026-11-28", client, self.storage, allow_open_day=True,
                              now_fn=lambda: fixed_now)
        self.assertEqual(res["status"], "SUCCESS")
        env = self.storage.load_json(res["incoming_key"])
        self.assertEqual(len(env["hours_requested"]), 17)
        self.assertEqual(env["hours_requested"][0], "2026-11-28 00:00")
        self.assertEqual(env["hours_requested"][-1], "2026-11-28 16:00")

    def test_rain_too_many_failed_hours_does_not_write_incoming(self):
        # Fail 5 hours on a 24-hour day -> only 19 fetched (< 20 min) -> FAILED, no incoming file
        fail_set = {f"2026-10-01 {h:02d}:00" for h in range(5)}
        client = self._make_client(fail_hours=fail_set)
        fixed_now = datetime(2026, 11, 28, 9, 30, 0, tzinfo=UTC)
        res = ingest_rain_day("2026-10-01", client, self.storage, now_fn=lambda: fixed_now)
        self.assertEqual(res["status"], "FAILED")
        self.assertEqual(self.storage.list_keys("incoming/popnix/dt=2026-10-01"), [])

    def test_backfill_idempotency_skips_existing_with_zero_api_calls(self):
        client = self._make_client()
        fixed_now = datetime(2026, 11, 28, 9, 30, 0, tzinfo=UTC)

        run1 = run_backfill(
            dataset="roads", start_date="2026-10-01", end_date="2026-10-03",
            client=client, storage=self.storage, now_fn=lambda: fixed_now,
        )
        self.assertEqual(run1["success"], 3)
        self.assertEqual(run1["skipped"], 0)
        # 1 shared snapshot + 3 frames = 4 requests
        self.assertEqual(len(self.request_urls), 4)

        self.request_urls.clear()
        run2 = run_backfill(
            dataset="roads", start_date="2026-10-01", end_date="2026-10-03",
            client=client, storage=self.storage, now_fn=lambda: fixed_now,
        )
        self.assertEqual(run2["skipped"], 3)
        self.assertEqual(run2["success"], 0)
        self.assertEqual(len(self.request_urls), 0)

        # --force re-fetches
        run3 = run_backfill(
            dataset="roads", start_date="2026-10-03", end_date="2026-10-03",
            client=client, storage=self.storage, force=True, now_fn=lambda: fixed_now,
        )
        self.assertEqual(run3["success"], 1)
        self.assertEqual(len(self.request_urls), 2)

    # --- service dates: closed days only, nothing before POPNIX has data ---

    def test_open_day_is_rejected_by_default(self):
        client = self._make_client()
        now = datetime(2026, 11, 28, 9, 30, 0, tzinfo=UTC)  # 16:30 in Bangkok
        with self.assertRaises(ValueError):
            ingest_rain_day("2026-11-28", client, self.storage, now_fn=lambda: now)
        self.assertEqual(self.request_urls, [])

    def test_backfill_before_first_data_date_fails_before_any_request(self):
        client = self._make_client()
        now = datetime(2026, 11, 28, 9, 30, 0, tzinfo=UTC)
        with self.assertRaises(ValueError):
            run_backfill(dataset="all", start_date="2026-09-24", end_date="2026-10-01",
                         client=client, storage=self.storage, now_fn=lambda: now)
        self.assertEqual(self.request_urls, [])

    def test_partial_day_is_fetched_again_after_the_day_ends(self):
        client = self._make_client()
        during = datetime(2026, 11, 28, 9, 30, 0, tzinfo=UTC)
        first = ingest_roads_day("2026-11-28", client, self.storage, allow_open_day=True,
                                 now_fn=lambda: during)
        self.assertEqual(first["status"], "SUCCESS")
        after = datetime(2026, 11, 28, 18, 0, 0, tzinfo=UTC)  # 01:00 on 29 Nov in Bangkok
        again = run_backfill(dataset="roads", start_date="2026-11-28", end_date="2026-11-28",
                             client=client, storage=self.storage, now_fn=lambda: after)
        self.assertEqual(again["success"], 1)
        self.assertEqual(again["skipped"], 0)
        third = run_backfill(dataset="roads", start_date="2026-11-28", end_date="2026-11-28",
                             client=client, storage=self.storage, now_fn=lambda: after)
        self.assertEqual(third["skipped"], 1)

    def test_default_date_is_yesterday_in_bangkok(self):
        self.assertEqual(yesterday_bkk(datetime(2026, 11, 28, 18, 0, 0, tzinfo=UTC)), "2026-11-28")
        self.assertEqual(yesterday_bkk(datetime(2026, 11, 28, 9, 0, 0, tzinfo=UTC)), "2026-11-27")

    def test_lambda_handler_defaults_to_yesterday_and_validates_event(self):
        from unittest import mock
        captured = {}

        def fake_backfill(**kwargs):
            captured.update(kwargs)
            return {"days": 1, "success": 2, "skipped": 0, "failed": 0, "results": []}

        with mock.patch("src.ingest_popnix.run_backfill", side_effect=fake_backfill), \
                mock.patch("src.ingest_popnix.yesterday_bkk", return_value="2026-11-27"):
            out = lambda_handler({"storage_backend": "local"})
        self.assertEqual((captured["start_date"], captured["end_date"]), ("2026-11-27", "2026-11-27"))
        self.assertEqual(captured["dataset"], "all")
        self.assertEqual(out["window"], "2026-11-27..2026-11-27")
        with self.assertRaises(ValueError):
            lambda_handler({"dataset": "water"})
        with self.assertRaises(ValueError):
            lambda_handler({"force": "true"})


if __name__ == "__main__":
    unittest.main()
