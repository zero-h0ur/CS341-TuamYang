"""Manual post-CD operator helper to backfill POPNIX via AWS Lambda per day.

IMPORTANT (Hard Rule #3):
- Run manually from an authorized operator terminal ONLY AFTER PR merge + CD deploy.
- NEVER wire this script into GitHub Actions CI/CD workflows.

Examples:
  # 1) Demo / report evidence day first (with Step Functions execution check)
  python -X utf8 scripts/invoke_popnix_backfill.py --date 2026-10-03 --verify-sfn

  # 2) Full historical window (idempotent; skips days already ingested in S3)
  python -X utf8 scripts/invoke_popnix_backfill.py --start 2026-09-29 --end 2026-11-28
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.popnix import POPNIX_FIRST_DATA_DATE  # noqa: E402

BKK = timezone(timedelta(hours=7))
UTC = timezone.utc
TERMINAL_SFN_STATES = {"SUCCEEDED", "FAILED", "TIMED_OUT", "ABORTED"}


def _iter_dates(start_str: str, end_str: str) -> List[str]:
    start_d = date.fromisoformat(start_str)
    end_d = date.fromisoformat(end_str)
    if start_d > end_d:
        raise ValueError(f"start date ({start_str}) must be <= end date ({end_str})")
    days: List[str] = []
    cur = start_d
    while cur <= end_d:
        days.append(cur.isoformat())
        cur += timedelta(days=1)
    return days


def _default_lambda_client(region: str) -> Any:
    import boto3
    from botocore.config import Config

    # POPNIX 1-day ingestion sends 26 requests spaced by >=1s (~45-65s normal).
    # Disable SDK retries and raise read_timeout well above Lambda's 300s timeout
    # to avoid client-side 60s timeout + duplicate invocation.
    cfg = Config(read_timeout=360, connect_timeout=15, retries={"max_attempts": 1})
    return boto3.client("lambda", region_name=region, config=cfg)


def _default_sfn_client(region: str) -> Any:
    import boto3

    return boto3.client("stepfunctions", region_name=region)


def _find_state_machine_arn(sfn_client: Any, state_machine_name: str) -> str:
    paginator = sfn_client.get_paginator("list_state_machines")
    for page in paginator.paginate():
        for sm in page.get("stateMachines", []):
            if sm.get("name") == state_machine_name:
                return sm["stateMachineArn"]
    raise RuntimeError(f"State machine not found: {state_machine_name}")


def _verify_sfn_executions(
    sfn_client: Any,
    state_machine_name: str,
    batch_ids: List[str],
    *,
    timeout_sec: float = 60.0,
    poll_interval_sec: float = 3.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> List[Dict[str, str]]:
    if not batch_ids:
        return []
    sm_arn = _find_state_machine_arn(sfn_client, state_machine_name)
    found: Dict[str, Dict[str, str]] = {}
    inspected_inputs: Dict[str, str] = {}
    deadline = time.monotonic() + max(timeout_sec, 0.0)

    while True:
        resp = sfn_client.list_executions(stateMachineArn=sm_arn, maxResults=30)
        for item in resp.get("executions", []):
            exec_arn = item["executionArn"]
            if exec_arn not in inspected_inputs or item.get("status") == "RUNNING":
                detail = sfn_client.describe_execution(executionArn=exec_arn)
                inspected_inputs[exec_arn] = detail.get("input", "")
                status = detail.get("status", item.get("status", "UNKNOWN"))
            else:
                status = item.get("status", "UNKNOWN")

            raw_input = inspected_inputs[exec_arn]
            for bid in batch_ids:
                if bid in raw_input:
                    found[bid] = {
                        "batch_id": bid,
                        "execution_arn": exec_arn,
                        "status": status,
                    }

        all_terminal = len(found) == len(batch_ids) and all(
            entry["status"] in TERMINAL_SFN_STATES for entry in found.values()
        )
        if all_terminal or time.monotonic() >= deadline:
            break
        sleep_fn(poll_interval_sec)

    return [
        found.get(bid, {"batch_id": bid, "execution_arn": "", "status": "NOT_FOUND"})
        for bid in batch_ids
    ]


def invoke_popnix_backfill(
    *,
    start_date: str,
    end_date: str,
    function_name: str = "tuamyang-prod-ingest-popnix",
    state_machine_name: str = "tuamyang-prod-pipeline",
    region: str = "ap-southeast-1",
    dataset: str = "all",
    force: bool = False,
    allow_open_day: bool = False,
    verify_sfn: bool = False,
    sfn_wait_timeout_sec: float = 60.0,
    lambda_client: Any = None,
    sfn_client: Any = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep_fn: Callable[[float], None] = time.sleep,
    progress_fn: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Invoke POPNIX ingestion Lambda synchronously 1 day at a time over [start_date, end_date]."""
    if dataset not in ("roads", "rain", "all"):
        raise ValueError(f"dataset must be roads, rain, or all (got {dataset!r})")

    days = _iter_dates(start_date, end_date)
    first_valid = date.fromisoformat(POPNIX_FIRST_DATA_DATE)
    today_bkk = now_fn().astimezone(BKK).date()

    for d in days:
        parsed = date.fromisoformat(d)
        if parsed < first_valid:
            raise ValueError(
                f"POPNIX has no data before {POPNIX_FIRST_DATA_DATE} 15:00 BKK (got {d})"
            )
        if parsed > today_bkk:
            raise ValueError(f"Cannot backfill future Bangkok date {d} (today is {today_bkk})")

    lmb = lambda_client if lambda_client is not None else _default_lambda_client(region)
    invoked_days = 0
    succeeded_days = 0
    failed_days = 0
    deferred_open_days: List[str] = []
    day_results: List[Dict[str, Any]] = []
    produced_batch_ids: List[str] = []

    for idx, d in enumerate(days, start=1):
        if not allow_open_day and date.fromisoformat(d) == today_bkk:
            deferred_open_days.append(d)
            day_results.append(
                {
                    "date": d,
                    "status": "DEFERRED_OPEN_DAY",
                    "reason": (
                        f"{d} has not ended in Bangkok yet; wait until after 00:00 BKK "
                        "(or let tuamyang-prod-popnix-daily ingest it at 00:30 BKK)"
                    ),
                }
            )
            if progress_fn:
                progress_fn(f"[{idx}/{len(days)}] {d} -> DEFERRED_OPEN_DAY")
            continue

        req_payload: Dict[str, Any] = {"date": d, "dataset": dataset}
        if force:
            req_payload["force"] = True
        if allow_open_day:
            req_payload["allow_open_day"] = True

        invoked_days += 1
        resp = lmb.invoke(
            FunctionName=function_name,
            InvocationType="RequestResponse",
            Payload=json.dumps(req_payload).encode("utf-8"),
        )
        raw_body = resp["Payload"].read().decode("utf-8")
        body = json.loads(raw_body) if raw_body else {}

        if resp.get("FunctionError") or resp.get("StatusCode", 200) != 200:
            failed_days += 1
            day_results.append(
                {
                    "date": d,
                    "status": "FAILED",
                    "function_error": resp.get("FunctionError"),
                    "response": body,
                }
            )
            if progress_fn:
                progress_fn(f"[{idx}/{len(days)}] {d} -> FAILED ({resp.get('FunctionError')})")
            continue

        succeeded_days += 1
        for batch in body.get("batches", []):
            if batch.get("status") in ("SUCCESS", "PARTIAL") and batch.get("batch_id"):
                produced_batch_ids.append(batch["batch_id"])
        day_results.append({"date": d, "status": "OK", "response": body})
        if progress_fn:
            progress_fn(
                f"[{idx}/{len(days)}] {d} -> OK "
                f"(success={body.get('success', 0)} skipped={body.get('skipped', 0)})"
            )

    sfn_executions: List[Dict[str, str]] = []
    if verify_sfn and produced_batch_ids:
        sfn = sfn_client if sfn_client is not None else _default_sfn_client(region)
        sfn_executions = _verify_sfn_executions(
            sfn,
            state_machine_name,
            produced_batch_ids,
            timeout_sec=sfn_wait_timeout_sec,
            sleep_fn=sleep_fn,
        )

    return {
        "function_name": function_name,
        "region": region,
        "window": f"{start_date}..{end_date}",
        "requested_days": len(days),
        "invoked_days": invoked_days,
        "succeeded_days": succeeded_days,
        "failed_days": failed_days,
        "deferred_open_days": deferred_open_days,
        "sfn_executions": sfn_executions,
        "results": day_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", help="Single closed Bangkok date (YYYY-MM-DD), e.g. 2026-10-03")
    parser.add_argument("--start", help="Start Bangkok date (YYYY-MM-DD), e.g. 2026-09-29")
    parser.add_argument("--end", help="End Bangkok date (YYYY-MM-DD), e.g. 2026-11-28")
    parser.add_argument("--dataset", choices=["roads", "rain", "all"], default="all")
    parser.add_argument("--function-name", default="tuamyang-prod-ingest-popnix")
    parser.add_argument("--state-machine-name", default="tuamyang-prod-pipeline")
    parser.add_argument("--region", default="ap-southeast-1")
    parser.add_argument("--force", action="store_true", help="Re-fetch even if batch already exists")
    parser.add_argument("--allow-open-day", action="store_true", help="Allow ongoing Bangkok day")
    parser.add_argument(
        "--verify-sfn",
        action="store_true",
        help="Wait for and print matching Step Functions executions for newly ingested batches",
    )
    parser.add_argument("--output", help="Optional path to write full JSON summary")
    args = parser.parse_args()

    if args.date:
        start_d = end_d = args.date
    elif args.start and args.end:
        start_d, end_d = args.start, args.end
    else:
        parser.error("Provide either --date YYYY-MM-DD or both --start and --end")
        return 2

    try:
        summary = invoke_popnix_backfill(
            start_date=start_d,
            end_date=end_d,
            function_name=args.function_name,
            state_machine_name=args.state_machine_name,
            region=args.region,
            dataset=args.dataset,
            force=args.force,
            allow_open_day=args.allow_open_day,
            verify_sfn=args.verify_sfn,
            progress_fn=lambda msg: print(msg, file=sys.stderr, flush=True),
        )
    except ValueError as exc:
        print(f"[POPNIX-BACKFILL] Invalid arguments: {exc}", file=sys.stderr)
        return 2

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {k: v for k, v in summary.items() if k != "results"},
            ensure_ascii=False,
            indent=2,
        )
    )
    if summary["failed_days"] > 0:
        return 1
    if args.verify_sfn and any(e["status"] != "SUCCEEDED" for e in summary["sfn_executions"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
