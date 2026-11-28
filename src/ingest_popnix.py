"""POPNIX Flood Daily Batch Ingestion & Backfill CLI (Issue #21).

Aligned 100% with Issue #22 / PR #31 validation contract:
  - incoming/popnix/dt=YYYY-MM-DD/popnix_roads_pn-ro-YYYYMMDD-<hex>.json
  - incoming/popnix/dt=YYYY-MM-DD/popnix_rain_pn-ra-YYYYMMDD-<hex>.json
  - raw/popnix/roads/dt=YYYY-MM-DD/snapshot_<batch_id>.json
  - raw/popnix/roads/dt=YYYY-MM-DD/frames_<batch_id>.json
  - raw/popnix/rain/dt=YYYY-MM-DD/rain_HH_<batch_id>.json

Usage:
  python -X utf8 -m src.ingest_popnix --dataset all --start 2026-09-29 --end 2026-11-27 --backend local
  python -X utf8 -m src.ingest_popnix --backend local          # yesterday (Bangkok), same as the daily schedule

Only closed Bangkok days are ingested unless --allow-open-day is given. A batch
ingested before its day ended is not treated as complete, so the next run fetches
the full day instead of skipping it.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.popnix import (
    ATTRIBUTION_RAIN,
    ATTRIBUTION_ROADS,
    INCOMING_PREFIX,
    POPNIX_BASE_URL,
    POPNIX_FIRST_DATA_DATE,
    POPNIX_RAIN_MIN_HOURS,
    RAW_RAIN_PREFIX,
    RAW_ROADS_PREFIX,
)
from src.popnix_client import PopnixAPIError, PopnixClient, PopnixResponse
from src.storage import StorageDriver, get_storage
from src.utils.logger import log_ingestion_metric, setup_logger

BKK = timezone(timedelta(hours=7))
UTC = timezone.utc
logger = setup_logger("ingest_popnix")

ROADS_FILE_RE = re.compile(r"/popnix_roads_(pn-ro-\d{8}-[0-9a-f]+)\.json$")
RAIN_FILE_RE = re.compile(r"/popnix_rain_(pn-ra-\d{8}-[0-9a-f]+)\.json$")


def _iter_dates(start_str: str, end_str: str) -> List[str]:
    start_d = date.fromisoformat(start_str)
    end_d = date.fromisoformat(end_str)
    if start_d > end_d:
        raise ValueError(f"start date ({start_str}) must be <= end date ({end_str})")
    days = []
    cur = start_d
    while cur <= end_d:
        days.append(cur.isoformat())
        cur += timedelta(days=1)
    return days


def yesterday_bkk(now_utc: Optional[datetime] = None) -> str:
    """Default service date: the last closed Bangkok day."""
    now_bkk = (now_utc or datetime.now(UTC)).astimezone(BKK)
    return (now_bkk.date() - timedelta(days=1)).isoformat()


def check_service_date(service_date_bkk: str, now_utc: datetime, allow_open_day: bool = False) -> None:
    """Reject days POPNIX has no data for, and days that have not ended yet."""
    day = date.fromisoformat(service_date_bkk)
    if day < date.fromisoformat(POPNIX_FIRST_DATA_DATE):
        raise ValueError(f"POPNIX has no data before {POPNIX_FIRST_DATA_DATE} 15:00 (got {service_date_bkk})")
    if not allow_open_day and day >= now_utc.astimezone(BKK).date():
        raise ValueError(f"{service_date_bkk} has not ended in Bangkok yet; "
                         "ingest closed days only or pass allow_open_day explicitly")


def _make_batch_id(kind: str, service_date_bkk: str) -> str:
    prefix = "pn-ro" if kind == "roads" else "pn-ra"
    ymd = service_date_bkk.replace("-", "")
    return f"{prefix}-{ymd}-{uuid.uuid4().hex[:6]}"


def _find_existing_batch(
    storage: StorageDriver,
    kind: str,
    service_date_bkk: str,
) -> Optional[str]:
    """Return existing valid incoming key for (kind, service_date_bkk) if present."""
    prefix = f"{INCOMING_PREFIX}/dt={service_date_bkk}"
    pattern = ROADS_FILE_RE if kind == "roads" else RAIN_FILE_RE
    expected_dtype = f"popnix_{kind}"

    for key in sorted(storage.list_keys(prefix)):
        if not pattern.search("/" + key.lstrip("/")):
            continue
        try:
            doc = storage.load_json(key)
        except Exception:
            continue
        if (
            isinstance(doc, dict)
            and doc.get("data_type") == expected_dtype
            and doc.get("service_date_bkk") == service_date_bkk
            and isinstance(doc.get("data"), list)
            and _ingested_after_day_end(doc, service_date_bkk)
        ):
            return key
    return None


def _ingested_after_day_end(doc: Dict[str, Any], service_date_bkk: str) -> bool:
    """A batch fetched while its day was still open is partial and must not block a full re-fetch."""
    try:
        ingested = datetime.fromisoformat(str(doc.get("ingested_at_bkk")))
    except ValueError:
        return False
    if ingested.tzinfo is None:
        ingested = ingested.replace(tzinfo=BKK)
    day_end = datetime.combine(date.fromisoformat(service_date_bkk) + timedelta(days=1),
                               datetime.min.time(), tzinfo=BKK)
    return ingested >= day_end


def build_roads_envelope(
    *,
    service_date_bkk: str,
    batch_id: str,
    snapshot_data: Dict[str, Any],
    frames_data: Dict[str, Any],
    sensors_snapshot_at_bkk: str,
    now_utc: datetime,
) -> Dict[str, Any]:
    """Build popnix_roads incoming envelope matching Issue #22 / PR #31 contract."""
    now_bkk = now_utc.astimezone(BKK)
    roads_list = snapshot_data.get("roads") or []
    snapshot_by_code: Dict[str, Dict[str, Any]] = {}
    ordered_codes: List[str] = []

    for r in roads_list:
        code = str(r["code"])
        if code not in snapshot_by_code:
            snapshot_by_code[code] = r
            ordered_codes.append(code)

    frames_st = frames_data.get("st") or {}
    for code in sorted(frames_st.keys()):
        code_str = str(code)
        if code_str not in snapshot_by_code:
            ordered_codes.append(code_str)

    records: List[Dict[str, Any]] = []
    for code in ordered_codes:
        meta = snapshot_by_code.get(code) or {}
        raw_values = frames_st.get(code)
        records.append({
            "code": code,
            "name": meta.get("name"),
            "road": meta.get("road"),
            "district": meta.get("district"),
            "lat": meta.get("lat"),
            "lng": meta.get("lng"),
            "level": meta.get("level"),
            "msg_fail": meta.get("msg_fail"),
            "measured_at": meta.get("measured_at"),
            "values": raw_values if isinstance(raw_values, list) else None,
        })

    return {
        "envelope_version": "1.0",
        "data_type": "popnix_roads",
        "batch_id": batch_id,
        "is_mock": False,
        "service_date_bkk": service_date_bkk,
        "ingested_at_utc": now_utc.isoformat(),
        "ingested_at_bkk": now_bkk.isoformat(),
        "source": POPNIX_BASE_URL,
        "attribution": ATTRIBUTION_ROADS,
        "frames_meta": {
            "step": frames_data.get("step"),
            "t0": frames_data.get("t0"),
            "n": frames_data.get("n"),
        },
        "sensors_snapshot_at_bkk": sensors_snapshot_at_bkk,
        "record_count": len(records),
        "data": records,
    }


def _extract_rain_stations(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("stations"), list):
        return payload["stations"]
    if isinstance(payload, list):
        return payload
    return []


def build_rain_envelope(
    *,
    service_date_bkk: str,
    batch_id: str,
    hours_requested: List[str],
    failed_hours: List[str],
    hourly_payloads: List[Tuple[str, Any]],
    now_utc: datetime,
) -> Dict[str, Any]:
    """Build popnix_rain incoming envelope matching Issue #22 / PR #31 contract.

    Flattens to 1 row per (hour, station) without deduplicating cross-agency pairs
    (deduplication/flagging is handled downstream in Issue #22 validation).
    """
    now_bkk = now_utc.astimezone(BKK)
    records: List[Dict[str, Any]] = []

    for at_bkk, payload in hourly_payloads:
        for st in _extract_rain_stations(payload):
            records.append({
                "at_bkk": at_bkk,
                "code": str(st.get("code", "")),
                "name": st.get("name"),
                "agency": st.get("agency"),
                "district": st.get("district"),
                "province": st.get("province"),
                "lat": st.get("lat"),
                "lng": st.get("lng"),
                "measured_at": st.get("measured_at"),
                "r1h": st.get("r1h"),
                "r3h": st.get("r3h"),
                "r24h": st.get("r24h"),
                "online": st.get("online"),
            })

    return {
        "envelope_version": "1.0",
        "data_type": "popnix_rain",
        "batch_id": batch_id,
        "is_mock": False,
        "service_date_bkk": service_date_bkk,
        "ingested_at_utc": now_utc.isoformat(),
        "ingested_at_bkk": now_bkk.isoformat(),
        "source": POPNIX_BASE_URL,
        "attribution": ATTRIBUTION_RAIN,
        "hours_requested": list(hours_requested),
        "failed_hours": list(failed_hours),
        "record_count": len(records),
        "data": records,
    }


def _hours_for_day(service_date_bkk: str, now_bkk: datetime) -> List[str]:
    """Return 24 hours for closed past days, or 00:00..current hour for ongoing today."""
    today_bkk = now_bkk.date().isoformat()
    max_hour = now_bkk.hour if service_date_bkk == today_bkk else 23
    return [f"{service_date_bkk} {h:02d}:00" for h in range(max_hour + 1)]


def ingest_roads_day(
    service_date_bkk: str,
    client: PopnixClient,
    storage: StorageDriver,
    *,
    force: bool = False,
    allow_open_day: bool = False,
    cached_snapshot: Optional[Tuple[PopnixResponse, str]] = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Dict[str, Any]:
    """Ingest one Bangkok day of POPNIX road sensors + 10-minute frames."""
    check_service_date(service_date_bkk, now_fn(), allow_open_day)
    if not force:
        existing = _find_existing_batch(storage, "roads", service_date_bkk)
        if existing:
            logger.info("[SKIP] popnix_roads %s already exists at %s", service_date_bkk, existing)
            return {
                "status": "SKIPPED",
                "dataset": "popnix_roads",
                "service_date_bkk": service_date_bkk,
                "incoming_key": existing,
            }

    t_start = time.time()
    batch_id = _make_batch_id("roads", service_date_bkk)

    if cached_snapshot is not None:
        snap_resp, snap_at_bkk = cached_snapshot
    else:
        snap_resp = client.fetch_roads_snapshot()
        snap_at_bkk = now_fn().astimezone(BKK).isoformat()

    frames_resp = client.fetch_roads_frames(service_date_bkk)
    now_utc = now_fn()

    envelope = build_roads_envelope(
        service_date_bkk=service_date_bkk,
        batch_id=batch_id,
        snapshot_data=snap_resp.data,
        frames_data=frames_resp.data,
        sensors_snapshot_at_bkk=snap_at_bkk,
        now_utc=now_utc,
    )

    # Atomic order: write unmodified raw payloads FIRST, then incoming envelope LAST.
    raw_snap_key = f"{RAW_ROADS_PREFIX}/dt={service_date_bkk}/snapshot_{batch_id}.json"
    raw_frames_key = f"{RAW_ROADS_PREFIX}/dt={service_date_bkk}/frames_{batch_id}.json"
    incoming_key = f"{INCOMING_PREFIX}/dt={service_date_bkk}/popnix_roads_{batch_id}.json"

    storage.save_raw_bytes(raw_snap_key, snap_resp.raw_bytes)
    storage.save_raw_bytes(raw_frames_key, frames_resp.raw_bytes)
    incoming_uri = storage.save_json(incoming_key, envelope)

    duration = time.time() - t_start
    log_ingestion_metric(
        logger=logger,
        batch_id=batch_id,
        data_type="popnix_roads",
        record_count=envelope["record_count"],
        duration_sec=duration,
        destination=incoming_uri,
        status="SUCCESS",
    )
    return {
        "status": "SUCCESS",
        "dataset": "popnix_roads",
        "service_date_bkk": service_date_bkk,
        "batch_id": batch_id,
        "record_count": envelope["record_count"],
        "incoming_key": incoming_key,
        "raw_keys": [raw_snap_key, raw_frames_key],
        "duration_sec": round(duration, 3),
    }


def ingest_rain_day(
    service_date_bkk: str,
    client: PopnixClient,
    storage: StorageDriver,
    *,
    force: bool = False,
    allow_open_day: bool = False,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Dict[str, Any]:
    """Ingest one Bangkok day of POPNIX hourly rain snapshots (up to 24 requests)."""
    check_service_date(service_date_bkk, now_fn(), allow_open_day)
    if not force:
        existing = _find_existing_batch(storage, "rain", service_date_bkk)
        if existing:
            logger.info("[SKIP] popnix_rain %s already exists at %s", service_date_bkk, existing)
            return {
                "status": "SKIPPED",
                "dataset": "popnix_rain",
                "service_date_bkk": service_date_bkk,
                "incoming_key": existing,
            }

    t_start = time.time()
    batch_id = _make_batch_id("rain", service_date_bkk)
    now_bkk = now_fn().astimezone(BKK)
    hours_requested = _hours_for_day(service_date_bkk, now_bkk)

    hourly_responses: List[Tuple[str, PopnixResponse]] = []
    failed_hours: List[str] = []

    for at_bkk in hours_requested:
        try:
            resp = client.fetch_rain_snapshot(at_bkk)
            hourly_responses.append((at_bkk, resp))
        except PopnixAPIError as exc:
            logger.warning("popnix_rain %s failed: %s", at_bkk, exc)
            failed_hours.append(at_bkk)

    min_required = min(POPNIX_RAIN_MIN_HOURS, len(hours_requested))
    if len(hourly_responses) < min_required:
        return {
            "status": "FAILED",
            "dataset": "popnix_rain",
            "service_date_bkk": service_date_bkk,
            "batch_id": batch_id,
            "hours_fetched": len(hourly_responses),
            "hours_required": min_required,
            "failed_hours": failed_hours,
            "error": f"Only {len(hourly_responses)}/{len(hours_requested)} hours fetched (min {min_required})",
        }

    now_utc = now_fn()
    envelope = build_rain_envelope(
        service_date_bkk=service_date_bkk,
        batch_id=batch_id,
        hours_requested=hours_requested,
        failed_hours=failed_hours,
        hourly_payloads=[(at_bkk, resp.data) for at_bkk, resp in hourly_responses],
        now_utc=now_utc,
    )

    # Atomic order: write unmodified raw hourly payloads FIRST, then incoming envelope LAST.
    raw_keys: List[str] = []
    for at_bkk, resp in hourly_responses:
        hh = at_bkk[11:13]
        raw_key = f"{RAW_RAIN_PREFIX}/dt={service_date_bkk}/rain_{hh}_{batch_id}.json"
        storage.save_raw_bytes(raw_key, resp.raw_bytes)
        raw_keys.append(raw_key)

    incoming_key = f"{INCOMING_PREFIX}/dt={service_date_bkk}/popnix_rain_{batch_id}.json"
    incoming_uri = storage.save_json(incoming_key, envelope)

    duration = time.time() - t_start
    status = "SUCCESS" if not failed_hours else "PARTIAL"
    log_ingestion_metric(
        logger=logger,
        batch_id=batch_id,
        data_type="popnix_rain",
        record_count=envelope["record_count"],
        duration_sec=duration,
        destination=incoming_uri,
        status=status,
    )
    return {
        "status": status,
        "dataset": "popnix_rain",
        "service_date_bkk": service_date_bkk,
        "batch_id": batch_id,
        "record_count": envelope["record_count"],
        "hours_fetched": len(hourly_responses),
        "failed_hours": failed_hours,
        "incoming_key": incoming_key,
        "raw_keys": raw_keys,
        "duration_sec": round(duration, 3),
    }


def run_backfill(
    *,
    dataset: str,
    start_date: str,
    end_date: str,
    client: PopnixClient,
    storage: StorageDriver,
    force: bool = False,
    allow_open_day: bool = False,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Dict[str, Any]:
    """Run idempotent daily backfill over [start_date, end_date] inclusive."""
    days = _iter_dates(start_date, end_date)
    now = now_fn()
    for d in days:  # fail before any API call if the window is invalid
        check_service_date(d, now, allow_open_day)
    results: List[Dict[str, Any]] = []

    cached_snapshot: Optional[Tuple[PopnixResponse, str]] = None
    if dataset in ("roads", "all"):
        # Check if any day actually needs fetching before pulling snapshot once
        needs_roads = any(
            force or _find_existing_batch(storage, "roads", d) is None
            for d in days
        )
        if needs_roads:
            snap_resp = client.fetch_roads_snapshot()
            snap_at_bkk = now_fn().astimezone(BKK).isoformat()
            cached_snapshot = (snap_resp, snap_at_bkk)

        for d in days:
            try:
                res = ingest_roads_day(
                    d, client, storage, force=force, allow_open_day=allow_open_day,
                    cached_snapshot=cached_snapshot, now_fn=now_fn,
                )
            except PopnixAPIError as exc:
                logger.error("[FAILED] popnix_roads %s: %s", d, exc)
                res = {"status": "FAILED", "dataset": "popnix_roads", "service_date_bkk": d, "error": str(exc)}
            results.append(res)

    if dataset in ("rain", "all"):
        for d in days:
            try:
                res = ingest_rain_day(d, client, storage, force=force,
                                      allow_open_day=allow_open_day, now_fn=now_fn)
            except PopnixAPIError as exc:
                logger.error("[FAILED] popnix_rain %s: %s", d, exc)
                res = {"status": "FAILED", "dataset": "popnix_rain", "service_date_bkk": d, "error": str(exc)}
            results.append(res)

    summary = {
        "days": len(days),
        "success": sum(1 for r in results if r["status"] in ("SUCCESS", "PARTIAL")),
        "skipped": sum(1 for r in results if r["status"] == "SKIPPED"),
        "failed": sum(1 for r in results if r["status"] == "FAILED"),
        "results": results,
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="POPNIX Flood Daily Batch Ingestion & Backfill")
    parser.add_argument("--dataset", choices=["roads", "rain", "all"], default="all")
    parser.add_argument("--date", help="Single Bangkok date (YYYY-MM-DD)")
    parser.add_argument("--start", help="Backfill start date (YYYY-MM-DD)")
    parser.add_argument("--end", help="Backfill end date (YYYY-MM-DD)")
    parser.add_argument("--backend", choices=["local", "s3"], default=None)
    parser.add_argument("--force", action="store_true", help="Re-fetch even if a batch exists for the day")
    parser.add_argument("--allow-open-day", action="store_true",
                        help="Allow today's Bangkok date (partial day; the next run re-fetches it)")
    args = parser.parse_args()

    if args.date:
        start_d = end_d = args.date
    elif args.start and args.end:
        start_d, end_d = args.start, args.end
    else:
        start_d = end_d = yesterday_bkk()

    storage = get_storage(args.backend)
    client = PopnixClient()
    try:
        summary = run_backfill(
            dataset=args.dataset,
            start_date=start_d,
            end_date=end_d,
            client=client,
            storage=storage,
            force=args.force,
            allow_open_day=args.allow_open_day,
        )
    except ValueError as exc:
        print(f"[POPNIX] {exc}")
        return 2
    print(
        f"[POPNIX] dataset={args.dataset} window={start_d}..{end_d} "
        f"success={summary['success']} skipped={summary['skipped']} failed={summary['failed']}"
    )
    return 0 if summary["failed"] == 0 else 1


def lambda_handler(event=None, context=None):
    """Scheduled run ingests yesterday (Bangkok). Backfill: {"date": "YYYY-MM-DD"} or
    {"start": ..., "end": ...}; optional "dataset" (roads | rain | all) and "force"."""
    event = event or {}
    if not isinstance(event, dict):
        raise ValueError("Event must be a JSON object")
    for option in ("force", "allow_open_day"):
        if option in event and type(event[option]) is not bool:
            raise ValueError(f"{option} must be a JSON boolean")
    dataset = event.get("dataset", "all")
    if dataset not in ("roads", "rain", "all"):
        raise ValueError("dataset must be roads, rain or all")
    start_d = event.get("start") or event.get("date") or yesterday_bkk()
    end_d = event.get("end") or event.get("date") or start_d
    backend = event.get("storage_backend") or ("s3" if os.getenv("AWS_LAMBDA_FUNCTION_NAME") else None)
    summary = run_backfill(
        dataset=dataset,
        start_date=start_d,
        end_date=end_d,
        client=PopnixClient(),
        storage=get_storage(backend),
        force=event.get("force", False),
        allow_open_day=event.get("allow_open_day", False),
    )
    summary["window"] = f"{start_d}..{end_d}"
    if summary["failed"]:
        raise RuntimeError(f"POPNIX ingestion failed for {summary['failed']} batch(es): "
                           + "; ".join(f"{r['dataset']} {r['service_date_bkk']}: {r.get('error')}"
                                       for r in summary["results"] if r["status"] == "FAILED"))
    out = {k: v for k, v in summary.items() if k != "results"}
    out["batches"] = [{k: r.get(k) for k in ("dataset", "service_date_bkk", "status", "batch_id", "record_count")}
                      for r in summary["results"]]
    return out


if __name__ == "__main__":
    raise SystemExit(main())
