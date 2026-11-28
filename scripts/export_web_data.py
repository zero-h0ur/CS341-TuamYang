"""Static-first web data exporter for TUAMYANG (Unified 2-Window Explorer + What-If).

Reads scope from config/study_scope.json, risk tier thresholds from src/curated/thresholds.py,
paired station assignment from curated pipeline outputs (data/curated/khwaeng_hourly/),
Window 2 curated hourly data (data/curated/anusawari_hourly/anusawari_hourly.jsonl),
road sensor reference (reference/popnix_sensor_khwaeng.csv),
and 10-minute waterlevel + daily rainfall from data/raw/thaiwater/.

Outputs compact JSON files to web/public/data/:
  - meta.json
  - station.json
  - replay_2026_09.json
  - replay_2026_09_30_oct_03.json
  - comparison.json
  - khwaeng_map.json
  - dev_fixtures.json  (synthetic ANOMALY / NO_DATA test fixtures; dev-only in UI)
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.curated.thresholds import RISK_TIERS, classify_risk_tier

BKK = timezone(timedelta(hours=7))
UTC = timezone.utc

THAI_MONTHS_SHORT = {
    1: "ม.ค.",
    2: "ก.พ.",
    3: "มี.ค.",
    4: "เม.ย.",
    5: "พ.ค.",
    6: "มิ.ย.",
    7: "ก.ค.",
    8: "ส.ค.",
    9: "ก.ย.",
    10: "ต.ค.",
    11: "พ.ย.",
    12: "ธ.ค.",
}

THAI_MONTHS_FULL = {
    1: "มกราคม",
    2: "กุมภาพันธ์",
    3: "มีนาคม",
    4: "เมษายน",
    5: "พฤษภาคม",
    6: "มิถุนายน",
    7: "กรกฎาคม",
    8: "สิงหาคม",
    9: "กันยายน",
    10: "ตุลาคม",
    11: "พฤศจิกายน",
    12: "ธันวาคม",
}


def format_thai_month_year(month_id: str, full: bool = False) -> str:
    year_ad, month_num = (int(p) for p in month_id.split("-"))
    year_be = year_ad + 543
    m_name = THAI_MONTHS_FULL[month_num] if full else THAI_MONTHS_SHORT[month_num]
    return f"{m_name} {year_be}"


def format_thai_day_month(dt_str: str) -> str:
    d = date.fromisoformat(dt_str)
    return f"{d.day} {THAI_MONTHS_SHORT[d.month]}"


def format_thai_hour_label(dt_str: str, hour: int) -> str:
    return f"{format_thai_day_month(dt_str)} {hour:02d}:00"


def percentile_linear(sorted_vals: List[float], p: float) -> Optional[float]:
    """Linear-interpolated percentile on a pre-sorted list."""
    if not sorted_vals:
        return None
    idx = (len(sorted_vals) - 1) * (p / 100.0)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 3)


def load_scope(scope_path: Path) -> Dict[str, Any]:
    return json.loads(scope_path.read_text(encoding="utf-8"))


def load_curated_for_scope(
    curated_dir: Path,
    dates_bkk: List[str],
    khwaeng: str,
    khet: str,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for dt in dates_bkk:
        p = curated_dir / f"dt={dt}" / "khwaeng_hourly.jsonl"
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("khwaeng") == khwaeng and r.get("khet") == khet:
                rows.append(r)
    return rows


def load_road_sensors(
    csv_path: Path,
    khwaeng_code: str,
    excluded_types: List[str],
    excluded_codes: List[str],
) -> List[Dict[str, Any]]:
    sensors: List[Dict[str, Any]] = []
    if not csv_path.exists():
        return sensors
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("khwaeng_code") != khwaeng_code:
                continue
            if row.get("sensor_type") in excluded_types:
                continue
            if row.get("sensor_code") in excluded_codes:
                continue
            sensors.append({
                "sensor_code": row["sensor_code"],
                "sensor_type": row["sensor_type"],
                "name": row["name"],
                "road": row["road"],
                "latitude": float(row["lat"]),
                "longitude": float(row["lng"]),
                "khwaeng": row["khwaeng"],
                "khet": row["khet"],
            })
    sensors.sort(key=lambda s: s["sensor_code"])
    return sensors


def load_khwaeng_boundary_polygon(
    csv_path: Path,
    khwaeng_code: str,
    max_points: int = 120,
) -> List[List[float]]:
    """Extract and lightly decimate the real outer polygon ring [[lat, lng], ...] from WKT."""
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("khwaeng_code") != khwaeng_code:
                continue
            wkt = (row.get("wkt") or "").strip()
            if not wkt.startswith("POLYGON"):
                return []
            inner = wkt.split("((")[1].split("))")[0]
            ring_str = inner.split("),")[0]
            pts: List[List[float]] = []
            for pair in ring_str.split(","):
                parts = pair.strip().split()
                if len(parts) >= 2:
                    lng, lat = float(parts[0]), float(parts[1])
                    pts.append([round(lat, 5), round(lng, 5)])
            if len(pts) <= max_points:
                return pts
            step = max(1, len(pts) // max_points)
            sampled = pts[::step]
            if sampled[-1] != pts[-1]:
                sampled.append(pts[-1])
            return sampled
    return []


def compute_canal_house_thresholds(
    timeline: List[Dict[str, Any]],
    floor_heights_cm: Tuple[int, ...] = (0, 20, 50),
) -> List[Dict[str, Any]]:
    """Compute hours where canal water exceeds hypothetical canal-side 1st-floor elevations."""
    results: List[Dict[str, Any]] = []
    for floor_cm in floor_heights_cm:
        entered = [
            h for h in timeline
            if h.get("min_freeboard_cm") is not None and (-float(h["min_freeboard_cm"])) > floor_cm
        ]
        max_depth = (
            round(max((-float(h["min_freeboard_cm"]) - floor_cm) for h in entered))
            if entered else 0
        )
        results.append({
            "floor_above_bank_cm": floor_cm,
            "hours_entered": len(entered),
            "first_label_th": entered[0]["label_th"] if entered else None,
            "last_label_th": entered[-1]["label_th"] if entered else None,
            "max_depth_in_house_cm": max_depth,
        })
    return results


def extract_pipeline_pairing(curated_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Read paired water & rain station IDs directly from curated pipeline output."""
    if not curated_rows:
        raise ValueError("No curated rows found for configured scope; cannot determine paired stations.")
    water_ids = Counter(r["paired_water_station_id"] for r in curated_rows)
    rain_ids = Counter(r["paired_rain_station_id"] for r in curated_rows)
    water_st_id = water_ids.most_common(1)[0][0]
    rain_st_id = rain_ids.most_common(1)[0][0]
    sample = curated_rows[0]
    return {
        "water_station_id": water_st_id,
        "water_station_name": sample.get("water_station_name", ""),
        "canal_name": sample.get("canal_name", ""),
        "rain_station_id": rain_st_id,
        "rain_station_name": sample.get("rain_station_name", ""),
        "khwaeng_center_latitude": sample.get("center_latitude"),
        "khwaeng_center_longitude": sample.get("center_longitude"),
    }


def compute_baseline_percentiles(
    raw_slots: List[Dict[str, Any]],
    start_date: str,
    end_date: str,
    expected_slots: int,
    label_th: str,
) -> Dict[str, Any]:
    window_slots = [r for r in raw_slots if start_date <= r.get("datetime", "")[:10] <= end_date]
    valid = [
        r for r in window_slots
        if r.get("waterlevel_msl") is not None and r.get("diff_wl_bank_m") is not None
    ]
    wls = sorted(float(r["waterlevel_msl"]) for r in valid)
    fbs_m = sorted(float(r["diff_wl_bank_m"]) for r in valid)
    fbs_cm = sorted(round(float(r["diff_wl_bank_m"]) * 100.0, 1) for r in valid)
    pct_keys = [("min", 0), ("p10", 10), ("p25", 25), ("p50", 50), ("p75", 75), ("p90", 90), ("p95", 95), ("max", 100)]
    return {
        "label_th": label_th,
        "start_date": start_date,
        "end_date": end_date,
        "n_readings": len(valid),
        "expected_slots": expected_slots,
        "completeness_pct": round(len(valid) / expected_slots * 100.0, 2) if expected_slots else 0.0,
        "waterlevel_msl": {k: percentile_linear(wls, v) for k, v in pct_keys},
        "freeboard_m": {k: percentile_linear(fbs_m, v) for k, v in pct_keys},
        "freeboard_cm": {
            k: round(percentile_linear(fbs_cm, v), 1) if percentile_linear(fbs_cm, v) is not None else None
            for k, v in pct_keys
        },
    }


def compute_continuity_audit(
    wl_slots: List[Dict[str, Any]],
    min_bank_msl: float,
) -> Dict[str, Any]:
    """Audit canal overflow continuity from 26 Sep 23:00 to 30 Sep 00:00 (inclusive)."""
    hourly_fbs: Dict[Tuple[str, int], List[float]] = defaultdict(list)
    for r in wl_slots:
        if r.get("waterlevel_msl") is None:
            continue
        dt_str = r["datetime"]
        d_key = dt_str[:10]
        h_key = int(dt_str[11:13])
        fb = float(r["diff_wl_bank_m"]) if r.get("diff_wl_bank_m") is not None else round(min_bank_msl - float(r["waterlevel_msl"]), 3)
        hourly_fbs[(d_key, h_key)].append(fb)

    # First overflow hour in Sep 24-26
    first_ov = None
    cur = datetime(2026, 9, 24, 0, 0, tzinfo=BKK)
    end_w1 = datetime(2026, 9, 26, 23, 0, tzinfo=BKK)
    while cur <= end_w1:
        fbs = hourly_fbs.get((cur.strftime("%Y-%m-%d"), cur.hour), [])
        if fbs and min(fbs) <= 0.0:
            first_ov = {
                "timestamp_bkk": cur.isoformat(),
                "label_th": format_thai_hour_label(cur.strftime("%Y-%m-%d"), cur.hour),
                "min_freeboard_cm": round(min(fbs) * 100.0, 1),
            }
            break
        cur += timedelta(hours=1)

    # Check every hour from 2026-09-26 23:00 through 2026-09-30 00:00
    gap_start = datetime(2026, 9, 26, 23, 0, tzinfo=BKK)
    gap_end = datetime(2026, 9, 30, 0, 0, tzinfo=BKK)
    hours_checked = 0
    hours_below_bank = 0
    hours_missing_data = 0
    missing_labels: List[str] = []

    t = gap_start
    while t <= gap_end:
        hours_checked += 1
        d_key = t.strftime("%Y-%m-%d")
        fbs = hourly_fbs.get((d_key, t.hour), [])
        if not fbs:
            hours_missing_data += 1
            missing_labels.append(format_thai_hour_label(d_key, t.hour))
        elif min(fbs) > 0.0:
            hours_below_bank += 1
        t += timedelta(hours=1)

    strictly_continuous = (hours_below_bank == 0 and hours_missing_data == 0)
    opening_phrase = (
        "น้ำคลองยังล้นตลิ่งจากช่วงที่ 1"
        if strictly_continuous
        else "น้ำถึงริมตลิ่งอยู่แล้วตั้งแต่ต้นช่วง"
    )
    return {
        "first_overflow_hour": first_ov,
        "bridge_start_bkk": gap_start.isoformat(),
        "bridge_end_bkk": gap_end.isoformat(),
        "hours_checked": hours_checked,
        "hours_below_bank": hours_below_bank,
        "hours_missing_data": hours_missing_data,
        "missing_hour_labels": missing_labels,
        "is_strictly_continuous": strictly_continuous,
        "w2_opening_phrase": opening_phrase,
    }


def make_bucket_finalizer(min_rep: int, min_hrs: int):
    def finalize_bucket(b: Dict[str, Any]) -> Dict[str, Any]:
        tot = b["total_reports"]
        fl = b["flood_reports"]
        hrs = b["hours_total"]
        ratio_pct = round(fl / tot * 100.0, 2) if tot > 0 else None
        has_enough = bool(tot >= min_rep and hrs >= min_hrs)
        return {
            **b,
            "flood_ratio_pct": ratio_pct,
            "has_enough_n": has_enough,
        }
    return finalize_bucket


def build_window2_replay(
    project_root: Path,
    scope: Dict[str, Any],
    w2_cfg: Dict[str, Any],
    water_st_id: int,
    min_bank_msl: float,
    continuity_audit: Dict[str, Any],
    finalize_bucket,
) -> Dict[str, Any]:
    dates_bkk: List[str] = w2_cfg["dates_bkk"]
    dates_set = set(dates_bkk)
    khwaeng = scope["khwaeng"]
    khet = scope["khet"]

    jsonl_path = project_root / "data" / "curated" / "anusawari_hourly" / "anusawari_hourly.jsonl"
    raw_by_hour: Dict[Tuple[str, int], Dict[str, Any]] = {}
    if jsonl_path.exists():
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("dt") in dates_set:
                raw_by_hour[(r["dt"], int(r["hour"]))] = r

    timeline: List[Dict[str, Any]] = []
    tier_agg: Dict[str, Dict[str, int]] = {
        t["id"]: {
            "hours_total": 0,
            "hours_with_reports": 0,
            "hours_zero_reports": 0,
            "total_reports": 0,
            "flood_reports": 0,
            "uncertain_reports": 0,
            "non_flood_reports": 0,
        }
        for t in RISK_TIERS
        if t["id"] != "SUSPECT_DATUM"
    }
    road_agg = {
        "road_flood_10cm": {
            "hours_total": 0, "hours_with_reports": 0, "hours_zero_reports": 0,
            "total_reports": 0, "flood_reports": 0, "uncertain_reports": 0, "non_flood_reports": 0,
        },
        "road_below_10cm": {
            "hours_total": 0, "hours_with_reports": 0, "hours_zero_reports": 0,
            "total_reports": 0, "flood_reports": 0, "uncertain_reports": 0, "non_flood_reports": 0,
        },
    }
    daily_agg: Dict[str, Dict[str, Any]] = {}

    for d_str in dates_bkk:
        daily_agg[d_str] = {
            "dt": d_str,
            "label_th": format_thai_day_month(d_str),
            "hours_total": 0,
            "hours_with_wl": 0,
            "hours_overflow": 0,
            "hours_road_10cm": 0,
            "hours_zero_reports": 0,
            "min_freeboard_m": None,
            "max_waterlevel_msl": None,
            "rainfall_sum_r1h_mm": 0.0,
            "total_reports": 0,
            "flood_reports": 0,
            "uncertain_reports": 0,
            "non_flood_reports": 0,
        }
        for hr in range(24):
            local_dt = datetime.strptime(f"{d_str} {hr:02d}:00", "%Y-%m-%d %H:%M").replace(tzinfo=BKK)
            utc_dt = local_dt.astimezone(UTC)
            rec = raw_by_hour.get((d_str, hr))

            if rec and rec.get("min_freeboard_m") is not None:
                readings_count = int(rec.get("water_readings_count") or 0)
                avg_wl = round(float(rec["avg_waterlevel_msl"]), 3)
                max_wl = round(float(rec["max_waterlevel_msl"]), 3)
                min_fb = round(float(rec["min_freeboard_m"]), 3)
                min_fb_cm = round(min_fb * 100.0, 1)
                data_status = "NORMAL"
            else:
                readings_count = 0
                avg_wl = None
                max_wl = None
                min_fb = None
                min_fb_cm = None
                data_status = "NO_DATA"

            tier = classify_risk_tier(min_fb, usable_for_freeboard=True)

            r1h = rec.get("r1h_mm") if rec else None
            r3h = rec.get("r3h_mm") if rec else None
            r24h = rec.get("r24h_mm") if rec else None
            road_usable = int(rec.get("road_sensors_usable") or 0) if rec else 0
            road_wet = int(rec.get("road_sensors_wet_count") or 0) if rec else 0
            road_wet_10 = int(rec.get("road_sensors_wet_10cm_count") or 0) if rec else 0
            max_road_cm = rec.get("max_road_depth_cm") if rec else None
            road_censored = bool(rec.get("road_depth_censored")) if rec else False
            if road_censored:
                max_road_disp = "≥ 20 ซม."
            elif max_road_cm is not None:
                max_road_disp = f"{round(float(max_road_cm))} ซม."
            else:
                max_road_disp = None
            wet_codes_str = (rec.get("wet_sensor_codes") or "") if rec else ""
            wet_codes = [c.strip() for c in wet_codes_str.split(",") if c.strip() and c.strip() != "TN.BKA.01"]

            tot_rep = int(rec.get("total_reports") or 0) if rec else 0
            fl_rep = int(rec.get("flood_reports") or 0) if rec else 0
            unc_rep = int(rec.get("uncertain_reports") or 0) if rec else 0
            nf_rep = int(rec.get("non_flood_reports") or 0) if rec else 0

            timeline.append({
                "index": len(timeline),
                "dt": d_str,
                "hour": hr,
                "timestamp_bkk": local_dt.isoformat(),
                "timestamp_utc": utc_dt.isoformat().replace("+00:00", "Z"),
                "label_th": format_thai_hour_label(d_str, hr),
                "readings_count": readings_count,
                "avg_waterlevel_msl": avg_wl,
                "max_waterlevel_msl": max_wl,
                "min_bank_msl": min_bank_msl,
                "min_freeboard_m": min_fb,
                "min_freeboard_cm": min_fb_cm,
                "risk_tier": tier,
                "data_status": data_status,
                "r1h_mm": r1h,
                "r3h_mm": r3h,
                "r24h_mm": r24h,
                "road_sensors_usable": road_usable,
                "road_sensors_wet_count": road_wet,
                "road_sensors_wet_10cm_count": road_wet_10,
                "max_road_depth_cm": max_road_cm,
                "max_road_depth_display": max_road_disp,
                "road_depth_censored": road_censored,
                "wet_sensor_codes": wet_codes,
                "total_reports": tot_rep,
                "flood_reports": fl_rep,
                "uncertain_reports": unc_rep,
                "non_flood_reports": nf_rep,
            })

            # Tier agg
            ta = tier_agg[tier]
            ta["hours_total"] += 1
            if tot_rep > 0:
                ta["hours_with_reports"] += 1
            else:
                ta["hours_zero_reports"] += 1
            ta["total_reports"] += tot_rep
            ta["flood_reports"] += fl_rep
            ta["uncertain_reports"] += unc_rep
            ta["non_flood_reports"] += nf_rep

            # Road agg (≥ 10 cm on ≥ 1 of 6 road sensors)
            r_key = "road_flood_10cm" if road_wet_10 >= 1 else "road_below_10cm"
            ra = road_agg[r_key]
            ra["hours_total"] += 1
            if tot_rep > 0:
                ra["hours_with_reports"] += 1
            else:
                ra["hours_zero_reports"] += 1
            ra["total_reports"] += tot_rep
            ra["flood_reports"] += fl_rep
            ra["uncertain_reports"] += unc_rep
            ra["non_flood_reports"] += nf_rep

            # Daily agg
            da = daily_agg[d_str]
            da["hours_total"] += 1
            if readings_count > 0:
                da["hours_with_wl"] += 1
            if min_fb is not None and min_fb <= 0.0:
                da["hours_overflow"] += 1
            if road_wet_10 >= 1:
                da["hours_road_10cm"] += 1
            if tot_rep == 0:
                da["hours_zero_reports"] += 1
            if min_fb is not None and (da["min_freeboard_m"] is None or min_fb < da["min_freeboard_m"]):
                da["min_freeboard_m"] = min_fb
            if max_wl is not None and (da["max_waterlevel_msl"] is None or max_wl > da["max_waterlevel_msl"]):
                da["max_waterlevel_msl"] = max_wl
            if r1h is not None:
                da["rainfall_sum_r1h_mm"] = round(da["rainfall_sum_r1h_mm"] + float(r1h), 1)
            da["total_reports"] += tot_rep
            da["flood_reports"] += fl_rep
            da["uncertain_reports"] += unc_rep
            da["non_flood_reports"] += nf_rep

    tier_summary = {k: finalize_bucket(v) for k, v in tier_agg.items()}
    daily_summary = [finalize_bucket(daily_agg[d]) for d in dates_bkk]

    non_ov_keys = ("HIGH_ALERT", "WATCH", "NORMAL")
    non_ov_raw = {
        "hours_total": sum(tier_agg[k]["hours_total"] for k in non_ov_keys),
        "hours_with_reports": sum(tier_agg[k]["hours_with_reports"] for k in non_ov_keys),
        "hours_zero_reports": sum(tier_agg[k]["hours_zero_reports"] for k in non_ov_keys),
        "total_reports": sum(tier_agg[k]["total_reports"] for k in non_ov_keys),
        "flood_reports": sum(tier_agg[k]["flood_reports"] for k in non_ov_keys),
        "uncertain_reports": sum(tier_agg[k]["uncertain_reports"] for k in non_ov_keys),
        "non_flood_reports": sum(tier_agg[k]["non_flood_reports"] for k in non_ov_keys),
    }
    overflow_vs_non_overflow = {
        "overflow": finalize_bucket(tier_agg["CRITICAL_OVERFLOW"]),
        "non_overflow": finalize_bucket(non_ov_raw),
        "excluded_no_telemetry_hours": tier_agg["NO_TELEMETRY"]["hours_total"],
        "excluded_no_telemetry_reports": tier_agg["NO_TELEMETRY"]["total_reports"],
        "confounding_note": "แยกผลของระดับน้ำคลองออกจากผลของฝนในพื้นที่ไม่ได้",
    }
    road_wet_vs_dry = {
        "road_flood_10cm": finalize_bucket(road_agg["road_flood_10cm"]),
        "road_below_10cm": finalize_bucket(road_agg["road_below_10cm"]),
    }

    valid_hours = [h for h in timeline if h["min_freeboard_m"] is not None]
    worst_hour = min(valid_hours, key=lambda h: h["min_freeboard_m"])
    first_below_bank = next((h for h in valid_hours if h["min_freeboard_m"] > 0.0), None)

    # Oct 3 factual summary
    oct3_hours = [h for h in timeline if h["dt"] == "2026-10-03"]
    oct3_valid = [h for h in oct3_hours if h["min_freeboard_cm"] is not None]
    oct3_closest = min(oct3_valid, key=lambda h: h["min_freeboard_cm"]) if oct3_valid else None
    oct3_road_10 = [h for h in oct3_hours if h["road_sensors_wet_10cm_count"] >= 1]
    oct3_11 = next((h for h in oct3_hours if h["hour"] == 11), None)
    oct3_12 = next((h for h in oct3_hours if h["hour"] == 12), None)

    oct3_summary = {
        "dt": "2026-10-03",
        "canal_always_below_bank": all(h["min_freeboard_m"] > 0.0 for h in oct3_valid),
        "closest_freeboard_cm": oct3_closest["min_freeboard_cm"] if oct3_closest else None,
        "closest_freeboard_cm_int": round(oct3_closest["min_freeboard_cm"]) if oct3_closest else None,
        "closest_hour_label_th": oct3_closest["label_th"] if oct3_closest else None,
        "road_10cm_hours": len(oct3_road_10),
        "road_10cm_first_label_th": oct3_road_10[0]["label_th"] if oct3_road_10 else None,
        "road_10cm_last_label_th": oct3_road_10[-1]["label_th"] if oct3_road_10 else None,
    }

    # Build factual milestones
    milestones: List[Dict[str, Any]] = []
    if timeline:
        h0 = timeline[0]
        rel0 = round(-h0["min_freeboard_cm"]) if h0["min_freeboard_cm"] is not None else None
        milestones.append({
            "index": 0,
            "label_th": h0["label_th"],
            "title_th": continuity_audit["w2_opening_phrase"],
            "detail_th": (
                f"เมื่อเริ่มช่วงที่ 2 ระดับน้ำคลองอยู่ที่ +{rel0} ซม. เหนือริมตลิ่งแล้ว "
                f"(ไม่มีข้อมูล 1 ชั่วโมงก่อนหน้านี้คือ 26 ก.ย. 23:00)"
                if rel0 is not None else continuity_audit["w2_opening_phrase"]
            ),
        })
    if worst_hour and worst_hour["index"] != 0:
        rel_w = round(-worst_hour["min_freeboard_cm"])
        milestones.append({
            "index": worst_hour["index"],
            "label_th": worst_hour["label_th"],
            "title_th": f"น้ำคลองสูงสุดในช่วงนี้ (+{rel_w} ซม.)",
            "detail_th": f"น้ำคลองบางบัวสูงกว่าริมตลิ่ง {rel_w} ซม. และจุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม. ({worst_hour['road_sensors_wet_10cm_count']} จาก 6 จุด)",
        })
    if first_below_bank:
        milestones.append({
            "index": first_below_bank["index"],
            "label_th": first_below_bank["label_th"],
            "title_th": "น้ำคลองลดลงต่ำกว่าริมตลิ่ง",
            "detail_th": f"ระดับน้ำคลองลดลงต่ำกว่าริมตลิ่งเหลือ -{round(first_below_bank['min_freeboard_cm'])} ซม. แต่จุดตรวจวัดบนถนนยังพบน้ำ ≥ 10 ซม. ({first_below_bank['road_sensors_wet_10cm_count']} จาก 6 จุด)",
        })
    if oct3_11:
        r11_str = f"{oct3_11['r1h_mm']} มม." if oct3_11["r1h_mm"] is not None else "—"
        r12_str = f"{oct3_12['r1h_mm']} มม." if (oct3_12 and oct3_12["r1h_mm"] is not None) else "—"
        codes_str = ", ".join(oct3_11["wet_sensor_codes"]) if oct3_11["wet_sensor_codes"] else "—"
        milestones.append({
            "index": oct3_11["index"],
            "label_th": oct3_11["label_th"],
            "title_th": "น้ำในคลองยังไม่ล้น แต่บนถนนมีน้ำขัง ≥ 10 ซม.",
            "detail_th": (
                f"ข้อเท็จจริงที่วัดได้: น้ำในคลองยังไม่ล้น (ต่ำกว่าขอบตลิ่ง {round(oct3_11['min_freeboard_cm'])} ซม.) "
                f"แต่จุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม. ({oct3_11['road_sensors_wet_10cm_count']} จาก 6 จุด คือ {codes_str} วัดได้ {oct3_11['max_road_depth_display']}) "
                f"ขณะที่สถานีวัดฝนวัดได้ {r11_str} เวลา 11:00 และ {r12_str} เวลา 12:00"
            ),
        })
    if oct3_12:
        milestones.append({
            "index": oct3_12["index"],
            "label_th": oct3_12["label_th"],
            "title_th": f"น้ำคลองยังไม่ล้น (ห่างขอบ {round(oct3_12['min_freeboard_cm'])} ซม.) แต่ถนนมีน้ำขัง {oct3_12['road_sensors_wet_10cm_count']} จาก 6 จุด",
            "detail_th": (
                f"ข้อเท็จจริงที่วัดได้: น้ำในคลองยังไม่ล้น (ต่ำกว่าขอบตลิ่ง {round(oct3_12['min_freeboard_cm'])} ซม.) "
                f"แต่จุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม. ถึง {oct3_12['road_sensors_wet_10cm_count']} จาก 6 จุด "
                f"(สูงสุด {oct3_12['max_road_depth_display']}) และมีเรื่องแจ้งน้ำท่วม {oct3_12['flood_reports']} จาก {oct3_12['total_reports']} เรื่อง"
            ),
        })

    # Compute 2x2 POPNIX vs Canal-only impact summary (flood reports per hour)
    def build_quad(rows_q: List[Dict[str, Any]], label_th: str) -> Dict[str, Any]:
        hrs = len(rows_q)
        fl = sum(r["flood_reports"] for r in rows_q)
        tot = sum(r["total_reports"] for r in rows_q)
        cens = sum(1 for r in rows_q if r["road_depth_censored"])
        return {
            "label_th": label_th,
            "hours": hrs,
            "flood_reports": fl,
            "total_reports": tot,
            "flood_per_hour": round(fl / hrs, 1) if hrs > 0 else None,
            "censored_hours": cens,
        }

    q_road_only = [
        h for h in timeline
        if h["min_freeboard_m"] is not None and h["min_freeboard_m"] > 0.0 and h["road_sensors_wet_10cm_count"] >= 1
    ]
    q_both = [
        h for h in timeline
        if h["min_freeboard_m"] is not None and h["min_freeboard_m"] <= 0.0 and h["road_sensors_wet_10cm_count"] >= 1
    ]
    q_neither = [
        h for h in timeline
        if h["min_freeboard_m"] is not None and h["min_freeboard_m"] > 0.0 and h["road_sensors_wet_10cm_count"] == 0
    ]
    q_canal_only = [
        h for h in timeline
        if h["min_freeboard_m"] is not None and h["min_freeboard_m"] <= 0.0 and h["road_sensors_wet_10cm_count"] == 0
    ]
    road_10_total = sum(1 for h in timeline if h["road_sensors_wet_10cm_count"] >= 1)
    censored_total = sum(1 for h in timeline if h["road_depth_censored"])
    popnix_impact_summary = {
        "headline_th": f"ถ้าดูแค่คลอง จะไม่เห็นน้ำขังบนถนน {len(q_road_only)} ชั่วโมง และช่วงนั้นมีรายงานน้ำท่วมต่อชั่วโมงสูงที่สุด",
        "road_10cm_total_hours": road_10_total,
        "censored_20cm_hours": censored_total,
        "quadrants": {
            "road_only_below_bank": build_quad(q_road_only, "บนถนนมีน้ำขัง ≥ 10 ซม. แต่น้ำในคลองยังไม่ล้น"),
            "both_canal_and_road": build_quad(q_both, "ทั้งน้ำคลองล้นตลิ่งและบนถนนมีน้ำขัง ≥ 10 ซม."),
            "neither": build_quad(q_neither, "น้ำในคลองยังไม่ล้นและบนถนน < 10 ซม."),
            "canal_only_no_road": build_quad(q_canal_only, "น้ำคลองล้นตลิ่งแต่บนถนน < 10 ซม."),
        },
        "caveat_th": (
            f"จุดตรวจวัดบนถนนมีเพดานวัดสูงสุดที่ 20 ซม. (แตะเพดาน {censored_total} จาก {road_10_total} ชม.) "
            "และวัดเฉพาะผิวถนน 6 จุด จึงช่วยจับน้ำขังบนถนนได้ดีขึ้น แต่ยังไม่สามารถระบุความลึกน้ำในบ้านรายหลังได้ตรงๆ"
        ),
    }

    reconciliation = {
        "overflow_flood": tier_agg["CRITICAL_OVERFLOW"]["flood_reports"],
        "non_overflow_flood": non_ov_raw["flood_reports"],
        "no_telemetry_flood": tier_agg["NO_TELEMETRY"]["flood_reports"],
        "total_flood": sum(h["flood_reports"] for h in timeline),
    }

    return {
        "window_id": w2_cfg["id"],
        "window_label_th": w2_cfg["label_th"],
        "khwaeng": khwaeng,
        "khet": khet,
        "station_id": water_st_id,
        "timezone": scope["timezone"],
        "has_road_sensors": True,
        "has_hourly_rain": True,
        "total_hours": len(timeline),
        "hours_with_reports": sum(1 for h in timeline if h["total_reports"] > 0),
        "hours_zero_reports": sum(1 for h in timeline if h["total_reports"] == 0),
        "hours_road_10cm": sum(1 for h in timeline if h["road_sensors_wet_10cm_count"] >= 1),
        "total_reports": sum(h["total_reports"] for h in timeline),
        "total_flood_reports": sum(h["flood_reports"] for h in timeline),
        "total_uncertain_reports": sum(h["uncertain_reports"] for h in timeline),
        "peak_overflow_hour": {
            "index": worst_hour["index"],
            "dt": worst_hour["dt"],
            "hour": worst_hour["hour"],
            "label_th": worst_hour["label_th"],
            "max_waterlevel_msl": worst_hour["max_waterlevel_msl"],
            "min_freeboard_m": worst_hour["min_freeboard_m"],
            "min_freeboard_cm": worst_hour["min_freeboard_cm"],
        },
        "first_overflow_hour": {
            "index": 0,
            "dt": timeline[0]["dt"],
            "hour": timeline[0]["hour"],
            "label_th": timeline[0]["label_th"],
            "min_freeboard_cm": timeline[0]["min_freeboard_cm"],
            "opening_phrase_th": continuity_audit["w2_opening_phrase"],
        } if timeline else None,
        "oct3_summary": oct3_summary,
        "popnix_impact_summary": popnix_impact_summary,
        "milestones": milestones,
        "reconciliation": reconciliation,
        "tier_summary": tier_summary,
        "overflow_vs_non_overflow": overflow_vs_non_overflow,
        "road_wet_vs_dry": road_wet_vs_dry,
        "daily_summary": daily_summary,
        "timeline": timeline,
    }


def export_web_data(
    project_root: Path = PROJECT_ROOT,
    output_dir: Optional[Path] = None,
) -> Dict[str, Path]:
    scope = load_scope(project_root / "config" / "study_scope.json")
    out_dir = output_dir or (project_root / "web" / "public" / "data")
    out_dir.mkdir(parents=True, exist_ok=True)

    khwaeng = scope["khwaeng"]
    khet = scope["khet"]
    khwaeng_code = scope.get("khwaeng_code", "TH100502")
    ev_win = scope["event_window"]
    event_windows = scope["event_windows"]
    w1_cfg = event_windows[0]
    w2_cfg = event_windows[1]
    dates_bkk: List[str] = ev_win["dates_bkk"]
    base_win = scope["baseline_window"]
    min_rep = int(scope["min_sample_thresholds"]["min_reports_for_ratio"])
    min_hrs = int(scope["min_sample_thresholds"]["min_hours_for_summary"])
    road_def = scope["road_flood_definition"]
    finalize_bucket = make_bucket_finalizer(min_rep, min_hrs)

    # 1. Read curated rows for scoped khwaeng & extract pipeline station pairing
    curated_rows = load_curated_for_scope(
        project_root / "data" / "curated" / "khwaeng_hourly",
        dates_bkk,
        khwaeng,
        khet,
    )
    pairing = extract_pipeline_pairing(curated_rows)
    water_st_id = pairing["water_station_id"]
    rain_st_id = pairing["rain_station_id"]

    water_stations = json.loads((project_root / "reference" / "stations_water.json").read_text(encoding="utf-8"))
    rain_stations = json.loads((project_root / "reference" / "stations_rain.json").read_text(encoding="utf-8"))
    water_meta = next(s for s in water_stations if s["api_station_id"] == water_st_id)
    rain_meta = next(s for s in rain_stations if s["api_station_id"] == rain_st_id)

    road_sensors = load_road_sensors(
        project_root / "reference" / "popnix_sensor_khwaeng.csv",
        khwaeng_code=khwaeng_code,
        excluded_types=road_def["excluded_sensor_types"],
        excluded_codes=road_def["excluded_sensor_codes"],
    )

    # 2. Load raw 10-min waterlevel history for paired station (Sep 2026)
    wl_month = dates_bkk[0][:7]
    wl_hist_path = (
        project_root / "data" / "raw" / "thaiwater" / "waterlevel"
        / f"dt={wl_month}-01" / f"waterlevel_hist_st{water_st_id}_{wl_month.replace('-', '_')}.json"
    )
    wl_doc = json.loads(wl_hist_path.read_text(encoding="utf-8"))
    wl_slots = wl_doc.get("data", [])

    min_bank_msl = float(water_meta["min_bank_msl"])
    usable_fb = bool(water_meta.get("usable_for_freeboard", True))

    # Continuity audit between Window 1 and Window 2
    continuity_audit = compute_continuity_audit(wl_slots, min_bank_msl)

    # 3. Baseline percentiles (1-23 Sep 2026 only, no 2022 backfill)
    baseline = compute_baseline_percentiles(
        wl_slots,
        start_date=base_win["start_date"],
        end_date=base_win["end_date"],
        expected_slots=int(base_win["expected_10min_slots"]),
        label_th=base_win["label_th"],
    )

    # 4. Event window 1 10-min slots (432 expected) & completeness
    ev_slots = [r for r in wl_slots if dates_bkk[0] <= r.get("datetime", "")[:10] <= dates_bkk[-1]]
    ev_valid_slots = [r for r in ev_slots if r.get("waterlevel_msl") is not None]
    ev_missing_slots = [r["datetime"] for r in ev_slots if r.get("waterlevel_msl") is None]
    expected_slots = int(ev_win["expected_10min_slots"])

    hourly_wl_pts: Dict[Tuple[str, int], List[float]] = defaultdict(list)
    hourly_fb_pts: Dict[Tuple[str, int], List[float]] = defaultdict(list)

    for r in ev_valid_slots:
        dt_str = r["datetime"]
        d_key = dt_str[:10]
        h_key = int(dt_str[11:13])
        wl_val = float(r["waterlevel_msl"])
        fb_val = float(r["diff_wl_bank_m"]) if r.get("diff_wl_bank_m") is not None else round(min_bank_msl - wl_val, 3)
        hourly_wl_pts[(d_key, h_key)].append(wl_val)
        hourly_fb_pts[(d_key, h_key)].append(fb_val)

    # 5. Load daily rainfall for paired rain station (07:00 D to 07:00 D+1 hydrological buckets)
    rain_hist_path = (
        project_root / "data" / "raw" / "thaiwater" / "rain"
        / f"dt={wl_month}-01" / f"rain_monthly_st{rain_st_id}_{wl_month.replace('-', '_')}.json"
    )
    rain_doc = json.loads(rain_hist_path.read_text(encoding="utf-8"))
    rain_all_by_date: Dict[str, Optional[float]] = {
        rec["date"]: rec.get("rainfall_daily_mm")
        for rec in rain_doc.get("data", [])
    }

    def rain_bucket_date_for_hour(dt_str: str, hr: int) -> str:
        """ThaiWater daily rain is 07:00 D to 07:00 D+1; hours 00..06 belong to D-1's bucket."""
        d = date.fromisoformat(dt_str)
        if hr < 7:
            return (d - timedelta(days=1)).isoformat()
        return d.isoformat()

    # 6. Index curated Traffy reports by (dt, hour)
    curated_by_hour: Dict[Tuple[str, int], Dict[str, Any]] = {
        (r["dt"], int(r["hour"])): r for r in curated_rows
    }

    # 7. Build full 72-hour Bangkok grid for Window 1
    timeline: List[Dict[str, Any]] = []
    tier_agg: Dict[str, Dict[str, int]] = {
        t["id"]: {
            "hours_total": 0,
            "hours_with_reports": 0,
            "hours_zero_reports": 0,
            "total_reports": 0,
            "flood_reports": 0,
            "uncertain_reports": 0,
            "non_flood_reports": 0,
        }
        for t in RISK_TIERS
        if t["id"] != "SUSPECT_DATUM"
    }
    daily_agg: Dict[str, Dict[str, Any]] = {}

    for d_str in dates_bkk:
        daily_agg[d_str] = {
            "dt": d_str,
            "label_th": format_thai_day_month(d_str),
            "hours_total": 0,
            "hours_with_wl": 0,
            "hours_overflow": 0,
            "hours_zero_reports": 0,
            "min_freeboard_m": None,
            "max_waterlevel_msl": None,
            "rainfall_daily_mm": rain_all_by_date.get(d_str),
            "total_reports": 0,
            "flood_reports": 0,
            "uncertain_reports": 0,
            "non_flood_reports": 0,
        }
        for hr in range(24):
            local_dt = datetime.strptime(f"{d_str} {hr:02d}:00", "%Y-%m-%d %H:%M").replace(tzinfo=BKK)
            utc_dt = local_dt.astimezone(UTC)

            wls = hourly_wl_pts.get((d_str, hr), [])
            fbs = hourly_fb_pts.get((d_str, hr), [])
            readings_count = len(wls)

            if readings_count > 0:
                avg_wl = round(sum(wls) / readings_count, 3)
                max_wl = round(max(wls), 3)
                min_fb = round(min(fbs), 3)
                min_fb_cm = round(min_fb * 100.0, 1)
                data_status = "NORMAL" if usable_fb else "ANOMALY"
            else:
                avg_wl = None
                max_wl = None
                min_fb = None
                min_fb_cm = None
                data_status = "NO_DATA"

            tier = classify_risk_tier(min_fb, usable_for_freeboard=usable_fb)

            cur = curated_by_hour.get((d_str, hr))
            tot_rep = int(cur["total_reports"]) if cur else 0
            fl_rep = int(cur["flood_reports"]) if cur else 0
            unc_rep = int(cur["uncertain_reports"]) if cur else 0
            nf_rep = int(cur["non_flood_reports"]) if cur else 0

            b_date = rain_bucket_date_for_hour(d_str, hr)
            b_next = (date.fromisoformat(b_date) + timedelta(days=1)).isoformat()

            timeline.append({
                "index": len(timeline),
                "dt": d_str,
                "hour": hr,
                "timestamp_bkk": local_dt.isoformat(),
                "timestamp_utc": utc_dt.isoformat().replace("+00:00", "Z"),
                "label_th": format_thai_hour_label(d_str, hr),
                "readings_count": readings_count,
                "avg_waterlevel_msl": avg_wl,
                "max_waterlevel_msl": max_wl,
                "min_bank_msl": min_bank_msl,
                "min_freeboard_m": min_fb,
                "min_freeboard_cm": min_fb_cm,
                "risk_tier": tier,
                "data_status": data_status,
                "rainfall_daily_mm": rain_all_by_date.get(b_date),
                "rain_bucket_date": b_date,
                "rain_bucket_label_th": f"{format_thai_day_month(b_date)} 07:00 – {format_thai_day_month(b_next)} 07:00",
                "total_reports": tot_rep,
                "flood_reports": fl_rep,
                "uncertain_reports": unc_rep,
                "non_flood_reports": nf_rep,
            })

            ta = tier_agg[tier]
            ta["hours_total"] += 1
            if tot_rep > 0:
                ta["hours_with_reports"] += 1
            else:
                ta["hours_zero_reports"] += 1
            ta["total_reports"] += tot_rep
            ta["flood_reports"] += fl_rep
            ta["uncertain_reports"] += unc_rep
            ta["non_flood_reports"] += nf_rep

            da = daily_agg[d_str]
            da["hours_total"] += 1
            if readings_count > 0:
                da["hours_with_wl"] += 1
            if min_fb is not None and min_fb <= 0.0:
                da["hours_overflow"] += 1
            if tot_rep == 0:
                da["hours_zero_reports"] += 1
            if min_fb is not None and (da["min_freeboard_m"] is None or min_fb < da["min_freeboard_m"]):
                da["min_freeboard_m"] = min_fb
            if max_wl is not None and (da["max_waterlevel_msl"] is None or max_wl > da["max_waterlevel_msl"]):
                da["max_waterlevel_msl"] = max_wl
            da["total_reports"] += tot_rep
            da["flood_reports"] += fl_rep
            da["uncertain_reports"] += unc_rep
            da["non_flood_reports"] += nf_rep

    # Build 07:00-07:00 rain buckets aligned to timeline indices
    rain_buckets_07_07: List[Dict[str, Any]] = []
    seen_buckets: Dict[str, Dict[str, Any]] = {}
    for h in timeline:
        bd = h["rain_bucket_date"]
        if bd not in seen_buckets:
            next_d = (date.fromisoformat(bd) + timedelta(days=1)).isoformat()
            entry = {
                "bucket_date": bd,
                "label_th": f"{format_thai_day_month(bd)} 07:00–{format_thai_day_month(next_d)} 07:00",
                "short_label_th": f"{format_thai_day_month(bd)}–{format_thai_day_month(next_d)}",
                "start_index": h["index"],
                "end_index": h["index"],
                "rainfall_mm": h["rainfall_daily_mm"],
            }
            seen_buckets[bd] = entry
            rain_buckets_07_07.append(entry)
        else:
            seen_buckets[bd]["end_index"] = h["index"]

    tier_summary = {k: finalize_bucket(v) for k, v in tier_agg.items()}
    daily_summary = [finalize_bucket(daily_agg[d]) for d in dates_bkk]

    non_ov_keys = ("HIGH_ALERT", "WATCH", "NORMAL")
    non_ov_raw = {
        "hours_total": sum(tier_agg[k]["hours_total"] for k in non_ov_keys),
        "hours_with_reports": sum(tier_agg[k]["hours_with_reports"] for k in non_ov_keys),
        "hours_zero_reports": sum(tier_agg[k]["hours_zero_reports"] for k in non_ov_keys),
        "total_reports": sum(tier_agg[k]["total_reports"] for k in non_ov_keys),
        "flood_reports": sum(tier_agg[k]["flood_reports"] for k in non_ov_keys),
        "uncertain_reports": sum(tier_agg[k]["uncertain_reports"] for k in non_ov_keys),
        "non_flood_reports": sum(tier_agg[k]["non_flood_reports"] for k in non_ov_keys),
    }
    overflow_vs_non_overflow = {
        "overflow": finalize_bucket(tier_agg["CRITICAL_OVERFLOW"]),
        "non_overflow": finalize_bucket(non_ov_raw),
        "excluded_no_telemetry_hours": tier_agg["NO_TELEMETRY"]["hours_total"],
        "excluded_no_telemetry_reports": tier_agg["NO_TELEMETRY"]["total_reports"],
        "confounding_note": "แยกผลของระดับน้ำออกจากผลของพายุไม่ได้",
    }

    valid_hours = [h for h in timeline if h["min_freeboard_m"] is not None]
    worst_hour = min(valid_hours, key=lambda h: h["min_freeboard_m"])
    first_overflow = next((h for h in valid_hours if h["min_freeboard_m"] <= 0.0), None)
    no_tel_hour = next((h for h in timeline if h["data_status"] == "NO_DATA"), None)

    w1_milestones: List[Dict[str, Any]] = []
    if first_overflow:
        w1_milestones.append({
            "index": first_overflow["index"],
            "label_th": first_overflow["label_th"],
            "title_th": "น้ำคลองเริ่มล้นริมตลิ่ง",
            "detail_th": f"ระดับน้ำคลองบางบัวสูงกว่าริมตลิ่ง +{round(-first_overflow['min_freeboard_cm'])} ซม. เป็นชั่วโมงแรกในช่วงนี้",
        })
    w1_milestones.append({
        "index": worst_hour["index"],
        "label_th": worst_hour["label_th"],
        "title_th": f"น้ำคลองสูงสุด (+{round(-worst_hour['min_freeboard_cm'])} ซม.)",
        "detail_th": f"น้ำคลองบางบัวสูงกว่าริมตลิ่งมากที่สุดในช่วงที่ 1 ที่ +{round(-worst_hour['min_freeboard_cm'])} ซม.",
    })
    if no_tel_hour:
        w1_milestones.append({
            "index": no_tel_hour["index"],
            "label_th": no_tel_hour["label_th"],
            "title_th": "สถานีวัดน้ำขาดสัญญาณ 1 ชั่วโมง",
            "detail_th": f"ไม่มีข้อมูลระดับน้ำในชั่วโมงนี้ จึงแยกออกจากสถิติล้น/ไม่ล้นตลิ่ง (มีเรื่องแจ้งน้ำท่วม {no_tel_hour['flood_reports']} เรื่อง)",
        })

    w1_reconciliation = {
        "overflow_flood": tier_agg["CRITICAL_OVERFLOW"]["flood_reports"],
        "non_overflow_flood": non_ov_raw["flood_reports"],
        "no_telemetry_flood": tier_agg["NO_TELEMETRY"]["flood_reports"],
        "total_flood": sum(h["flood_reports"] for h in timeline),
    }

    # Build Window 2 replay
    replay_w2_doc = build_window2_replay(
        project_root=project_root,
        scope=scope,
        w2_cfg=w2_cfg,
        water_st_id=water_st_id,
        min_bank_msl=min_bank_msl,
        continuity_audit=continuity_audit,
        finalize_bucket=finalize_bucket,
    )

    exported_at_bkk = datetime.now(BKK).isoformat(timespec="seconds")

    # Write 1: meta.json
    meta_doc = {
        "schema_version": "5.0",
        "exported_at_bkk": exported_at_bkk,
        "scope": {
            "khwaeng": khwaeng,
            "khet": khet,
            "khwaeng_code": khwaeng_code,
            "corridor": scope["corridor"],
            "banner_text": f"ครอบคลุมเฉพาะแขวง{khwaeng} เขต{khet} ({scope['corridor']}) — 2 ช่วงเวลา (24–26 ก.ย. และ 30 ก.ย.–3 ต.ค. 2569) พื้นที่อื่นยังไม่มีข้อมูล",
            "station_location_note": scope["station_location_note"],
            "window_comparison_note": scope["window_comparison_note"],
            "paired_water_station": {
                "api_station_id": water_st_id,
                "station_name_th": water_meta["station_name_th"],
                "canal_name_th": water_meta["river_name_th"],
            },
            "paired_rain_station": {
                "api_station_id": rain_st_id,
                "station_name_th": rain_meta["station_name_th"],
            },
            "rationale": scope["rationale"],
            "limitations": scope["limitations"],
        },
        "timezone": scope["timezone"],
        "utc_offset": scope["utc_offset"],
        "event_window": {
            **ev_win,
            "verified_first_utc": timeline[0]["timestamp_utc"],
            "verified_last_utc": timeline[-1]["timestamp_utc"],
        },
        "event_windows": event_windows,
        "road_flood_definition": road_def,
        "risk_tiers": RISK_TIERS,
        "min_sample_thresholds": scope["min_sample_thresholds"],
        "waterlevel_aggregation_method": "ใช้ค่าระยะห่างจากริมตลิ่งที่ใกล้ล้นที่สุดในแต่ละชั่วโมงจากข้อมูลทุก 10 นาที (สูงสุด 6 ค่า/ชม.)",
        "rain_daily_note": "ช่วงที่ 1 ใช้ข้อมูลฝนรายวันของ ThaiWater ซึ่งตัดรอบ 07:00–07:00 วันถัดไป (ยืนยันเทียบกับฝนรายชั่วโมง POPNIX) จึงแสดงเป็นแท่งครอบช่วง 07:00–07:00 และไม่สรุปว่าฝนตกก่อนหรือหลังน้ำขึ้น",
        "disclaimer": scope["disclaimer"],
    }

    # Write 2: station.json
    station_doc = {
        "api_station_id": water_st_id,
        "tele_station_oldcode": water_meta["tele_station_oldcode"],
        "station_name_th": water_meta["station_name_th"],
        "canal_name_th": water_meta["river_name_th"],
        "amphoe_th": water_meta["amphoe_th"],
        "tumbon_th": water_meta["tumbon_th"],
        "location_note": scope["station_location_note"],
        "is_inside_khwaeng": False,
        "boundary_distance_m": 14,
        "latitude": water_meta["latitude"],
        "longitude": water_meta["longitude"],
        "min_bank_msl": min_bank_msl,
        "ground_level_msl": water_meta["ground_level_msl"],
        "quality_flag": water_meta["quality_flag"],
        "usable_for_freeboard": usable_fb,
        "paired_rain_station": {
            "api_station_id": rain_st_id,
            "station_name_th": rain_meta["station_name_th"],
            "quality_flag": rain_meta["quality_flag"],
            "usable_for_rainfall": bool(rain_meta.get("usable_for_rainfall", True)),
        },
        "road_sensors": road_sensors,
        "excluded_sensors": [
            {
                "sensor_code": "TN.BKA.01",
                "sensor_type": "tunnel",
                "reason_th": "เป็นจุดตรวจวัดในอุโมงค์ จึงไม่นับรวมกับจุดตรวจวัดบนผิวถนน 6 จุด",
            }
        ],
        "event_completeness": {
            "valid_10min_slots": len(ev_valid_slots),
            "expected_10min_slots": expected_slots,
            "completeness_pct": round(len(ev_valid_slots) / expected_slots * 100.0, 2),
            "missing_10min_slots": ev_missing_slots,
            "hours_with_telemetry": sum(1 for h in timeline if h["readings_count"] > 0),
            "expected_hours": len(timeline),
        },
        "baseline_percentiles": baseline,
    }

    # Write 3: replay_2026_09.json (Window 1)
    replay_doc = {
        "window_id": w1_cfg["id"],
        "window_label_th": w1_cfg["label_th"],
        "khwaeng": khwaeng,
        "khet": khet,
        "station_id": water_st_id,
        "timezone": scope["timezone"],
        "has_road_sensors": False,
        "has_hourly_rain": False,
        "total_hours": len(timeline),
        "hours_with_reports": sum(1 for h in timeline if h["total_reports"] > 0),
        "hours_zero_reports": sum(1 for h in timeline if h["total_reports"] == 0),
        "total_reports": sum(h["total_reports"] for h in timeline),
        "total_flood_reports": sum(h["flood_reports"] for h in timeline),
        "total_uncertain_reports": sum(h["uncertain_reports"] for h in timeline),
        "peak_overflow_hour": {
            "index": worst_hour["index"],
            "dt": worst_hour["dt"],
            "hour": worst_hour["hour"],
            "label_th": worst_hour["label_th"],
            "max_waterlevel_msl": worst_hour["max_waterlevel_msl"],
            "min_freeboard_m": worst_hour["min_freeboard_m"],
            "min_freeboard_cm": worst_hour["min_freeboard_cm"],
        },
        "first_overflow_hour": {
            "index": first_overflow["index"],
            "dt": first_overflow["dt"],
            "hour": first_overflow["hour"],
            "label_th": first_overflow["label_th"],
            "min_freeboard_cm": first_overflow["min_freeboard_cm"],
        } if first_overflow else None,
        "rain_buckets_07_07": rain_buckets_07_07,
        "milestones": w1_milestones,
        "reconciliation": w1_reconciliation,
        "tier_summary": tier_summary,
        "overflow_vs_non_overflow": overflow_vs_non_overflow,
        "daily_summary": daily_summary,
        "timeline": timeline,
    }

    # Write 4: comparison.json (Side-by-side ONLY — NO combined row!)
    w1_rain_vals = [b["rainfall_mm"] for b in rain_buckets_07_07 if b["rainfall_mm"] is not None]
    rain_24h_peak = max(w1_rain_vals) if w1_rain_vals else None
    w1_peak_cm = round(-worst_hour["min_freeboard_cm"], 1) if worst_hour["min_freeboard_cm"] is not None else None
    w2_ov = replay_w2_doc["overflow_vs_non_overflow"]["overflow"]
    w2_non = replay_w2_doc["overflow_vs_non_overflow"]["non_overflow"]

    comparison_doc = {
        "schema_version": "1.0",
        "has_combined_row": False,
        "no_combined_row_reason_th": "ไม่รวม 2 ช่วงเป็นแถวเดียว เพราะคนละช่วงเวลา (ฝนและวิธีคัดรายงานต่างกัน) และการรวมจะทำให้เห็นความต่างที่ไม่ได้มีอยู่จริงในช่วงที่ 2",
        "diff_note_th": scope["window_comparison_note"],
        "continuity_audit": continuity_audit,
        "home_summary_metrics": {
            "rain_24h_peak_mm": rain_24h_peak,
            "rain_24h_peak_int": round(rain_24h_peak) if rain_24h_peak is not None else None,
            "peak_cm": w1_peak_cm,
            "peak_cm_int": round(w1_peak_cm) if w1_peak_cm is not None else None,
            "flood_total": replay_doc["total_flood_reports"],
            "overflow_hours": w2_ov["hours_total"],
            "closest_cm": replay_w2_doc["oct3_summary"]["closest_freeboard_cm"],
            "closest_cm_int": replay_w2_doc["oct3_summary"]["closest_freeboard_cm_int"],
            "oct3_road_hours": replay_w2_doc["oct3_summary"]["road_10cm_hours"],
            "n_below_w1": overflow_vs_non_overflow["non_overflow"]["total_reports"],
            "flood_below_w1": overflow_vs_non_overflow["non_overflow"]["flood_reports"],
            "pct_over_w2": w2_ov["flood_ratio_pct"],
            "pct_below_w2": w2_non["flood_ratio_pct"],
            "over_w2_flood": w2_ov["flood_reports"],
            "over_w2_total": w2_ov["total_reports"],
            "below_w2_flood": w2_non["flood_reports"],
            "below_w2_total": w2_non["total_reports"],
            "canal_house_thresholds": {
                "sep24_26": compute_canal_house_thresholds(timeline, (0, 20, 50)),
                "sep30_oct03": compute_canal_house_thresholds(replay_w2_doc["timeline"], (0, 20, 50)),
            },
        },
        "windows": [
            {
                "id": w1_cfg["id"],
                "short_label_th": w1_cfg["short_label_th"],
                "label_th": w1_cfg["label_th"],
                "total_hours": replay_doc["total_hours"],
                "has_road_sensors": False,
                "has_hourly_rain": False,
                "traffy_method_th": w1_cfg["traffy_method_th"],
                "sources_th": w1_cfg["sources_th"],
                "rain_headline_th": f"สูงสุด {round(rain_24h_peak)} มม. ใน 24 ชม. (รอบ 07:00–07:00)" if rain_24h_peak is not None else "—",
                "peak_canal_above_bank_cm": w1_peak_cm,
                "total_reports": replay_doc["total_reports"],
                "total_flood_reports": replay_doc["total_flood_reports"],
                "overflow_vs_non_overflow": overflow_vs_non_overflow,
                "reconciliation": w1_reconciliation,
            },
            {
                "id": w2_cfg["id"],
                "short_label_th": w2_cfg["short_label_th"],
                "label_th": w2_cfg["label_th"],
                "total_hours": replay_w2_doc["total_hours"],
                "has_road_sensors": True,
                "has_hourly_rain": True,
                "traffy_method_th": w2_cfg["traffy_method_th"],
                "sources_th": w2_cfg["sources_th"],
                "rain_headline_th": "มีข้อมูลฝนรายชั่วโมง (r1h) จาก POPNIX",
                "peak_canal_above_bank_cm": round(-replay_w2_doc["peak_overflow_hour"]["min_freeboard_cm"], 1),
                "total_reports": replay_w2_doc["total_reports"],
                "total_flood_reports": replay_w2_doc["total_flood_reports"],
                "hours_road_10cm": replay_w2_doc["hours_road_10cm"],
                "oct3_summary": replay_w2_doc["oct3_summary"],
                "overflow_vs_non_overflow": replay_w2_doc["overflow_vs_non_overflow"],
                "road_wet_vs_dry": replay_w2_doc["road_wet_vs_dry"],
                "reconciliation": replay_w2_doc["reconciliation"],
            },
        ],
    }

    # Write 5: khwaeng_map.json (with real simplified TH100502 polygon from reference/khwaeng_boundaries.csv)
    boundary_polygon = load_khwaeng_boundary_polygon(
        project_root / "reference" / "khwaeng_boundaries.csv",
        khwaeng_code=khwaeng_code,
    )
    khwaeng_map_doc = {
        "khwaeng": khwaeng,
        "khet": khet,
        "khwaeng_code": khwaeng_code,
        "corridor": scope["corridor"],
        "station_location_note": scope["station_location_note"],
        "boundary_polygon": boundary_polygon,
        "station": {
            "api_station_id": water_st_id,
            "station_name_th": water_meta["station_name_th"],
            "canal_name_th": water_meta["river_name_th"],
            "latitude": water_meta["latitude"],
            "longitude": water_meta["longitude"],
            "is_inside_khwaeng": False,
            "boundary_distance_m": 14,
            "reference_radius_km": 2.0,
        },
        "report_centroid": {
            "latitude": pairing["khwaeng_center_latitude"],
            "longitude": pairing["khwaeng_center_longitude"],
            "note": "พิกัดเฉลี่ยของรายงาน Traffy Fondue ในแขวงอนุสาวรีย์ เขตบางเขน (ไม่ใช่ตำแหน่งสถานี)",
        },
        "road_sensors": road_sensors,
    }

    # Write 6: dev_fixtures.json (synthetic test fixtures, dev-only in UI)
    dev_fixtures_doc = {
        "is_synthetic_test_fixture": True,
        "warning_th": "ข้อมูลสังเคราะห์สำหรับทดสอบระบบเท่านั้น (Dev-Only) ไม่ใช่ข้อมูลจริงของแขวงอนุสาวรีย์ เขตบางเขน",
        "fixtures": [
            {
                "id": "SYNTHETIC_ANOMALY",
                "label_th": "ทดสอบสถานะ: เซ็นเซอร์ผิดปกติ (ANOMALY)",
                "data_status": "ANOMALY",
                "risk_tier": "SUSPECT_DATUM",
                "usable_for_freeboard": False,
                "min_freeboard_m": None,
                "min_freeboard_cm": None,
                "quality_flag": "SYNTHETIC_SUSPECT_DATUM",
                "reason_th": "จำลองกรณีเซ็นเซอร์วัดระดับน้ำผิดฐานอ้างอิง — ระบบต้องล็อกฉากและไม่คำนวณระดับความเสี่ยงน้ำท่วมอัตโนมัติ",
            },
            {
                "id": "SYNTHETIC_NO_DATA",
                "label_th": "ทดสอบสถานะ: ไม่มีข้อมูลระดับน้ำ (NO_DATA)",
                "data_status": "NO_DATA",
                "risk_tier": "NO_TELEMETRY",
                "usable_for_freeboard": True,
                "min_freeboard_m": None,
                "min_freeboard_cm": None,
                "quality_flag": "NO_TELEMETRY",
                "reason_th": "จำลองกรณีขาดสัญญาณจากสถานี — ระบบต้องล็อกฉากและห้ามเดาค่าระดับน้ำเป็น 0",
            },
        ],
    }

    outputs = {
        "meta": out_dir / "meta.json",
        "station": out_dir / "station.json",
        "replay": out_dir / "replay_2026_09.json",
        "replay_w2": out_dir / "replay_2026_09_30_oct_03.json",
        "comparison": out_dir / "comparison.json",
        "khwaeng_map": out_dir / "khwaeng_map.json",
        "dev_fixtures": out_dir / "dev_fixtures.json",
    }
    payloads = {
        "meta": meta_doc,
        "station": station_doc,
        "replay": replay_doc,
        "replay_w2": replay_w2_doc,
        "comparison": comparison_doc,
        "khwaeng_map": khwaeng_map_doc,
        "dev_fixtures": dev_fixtures_doc,
    }
    for key, path in outputs.items():
        path.write_text(json.dumps(payloads[key], ensure_ascii=False, indent=2), encoding="utf-8")

    monthly_written = export_monthly_data(
        project_root=project_root,
        out_dir=out_dir,
        min_bank_msl=min_bank_msl,
        exported_at_bkk=exported_at_bkk,
    )
    outputs.update(monthly_written)

    return outputs


HYPOTHETICAL_ASSET_THRESHOLDS = (
    ("พรมปูพื้น / ของวางบนพื้น", 5, 10),
    ("ประตูไม้หน้าบ้าน / วงกบ", 10, 20),
    ("โต๊ะกลาง / ชั้นวางทีวี", 15, 30),
    ("โซฟาห้องนั่งเล่น", 20, 40),
    ("เต้ารับไฟฟ้าชั้น 1 (ตำแหน่งล่าง 30 ซม.)", 25, 30),
    ("เครื่องใช้ไฟฟ้าชั้นล่าง (ตู้เย็น / ทีวี)", 30, 50),
)


def compute_monthly_house_impact(
    timeline: List[Dict[str, Any]],
    floor_heights_cm: Tuple[int, ...] = (-10, 0, 10, 20),
) -> Dict[str, Any]:
    """Compute monthly hypothetical canal-side house impact using the exact same physical guard
    as web/src/domain/damageModel.js (canal must overtop bank: min_freeboard_cm <= 0).
    """
    valid = [h for h in timeline if h.get("min_freeboard_cm") is not None]
    overflow_rows = [h for h in valid if float(h["min_freeboard_cm"]) <= 0.0]
    road_10_hours = sum(1 for h in timeline if int(h.get("road_sensors_wet_10cm_count") or 0) >= 1)

    peak_canal = min(valid, key=lambda h: float(h["min_freeboard_cm"])) if valid else None
    peak_info = (
        {
            "dt": peak_canal["dt"],
            "hour": peak_canal["hour"],
            "label_th": peak_canal["label_th"],
            "min_freeboard_cm": peak_canal["min_freeboard_cm"],
            "relative_bank_cm": round(-float(peak_canal["min_freeboard_cm"])),
        }
        if peak_canal
        else None
    )

    profiles: List[Dict[str, Any]] = []
    for floor_cm in floor_heights_cm:
        entered = [
            h for h in overflow_rows
            if (-float(h["min_freeboard_cm"]) - floor_cm) > 0.0
        ]
        max_depth = (
            round(max((-float(h["min_freeboard_cm"]) - floor_cm) for h in entered))
            if entered
            else 0
        )
        reached = [name for name, _, dmg in HYPOTHETICAL_ASSET_THRESHOLDS if max_depth >= dmg]
        at_risk = [name for name, risk, dmg in HYPOTHETICAL_ASSET_THRESHOLDS if risk <= max_depth < dmg]
        if floor_cm < 0:
            label_th = f"บ้านพื้นต่ำกว่าขอบตลิ่ง ({floor_cm} ซม.)"
        elif floor_cm == 0:
            label_th = "บ้านพื้นเสมอขอบตลิ่ง (+0 ซม.)"
        else:
            label_th = f"บ้านยกพื้นสูงกว่าขอบตลิ่ง (+{floor_cm} ซม.)"
        profiles.append({
            "floor_above_bank_cm": floor_cm,
            "label_th": label_th,
            "hours_entered": len(entered),
            "first_label_th": entered[0]["label_th"] if entered else None,
            "last_label_th": entered[-1]["label_th"] if entered else None,
            "max_depth_in_house_cm": max_depth,
            "items_reached": reached,
            "items_at_risk": at_risk,
        })

    return {
        "overflow_hours": len(overflow_rows),
        "road_10cm_hours": road_10_hours,
        "peak_canal_hour": peak_info,
        "house_profiles": profiles,
    }


def export_monthly_data(
    project_root: Path,
    out_dir: Path,
    min_bank_msl: float,
    exported_at_bkk: str,
) -> Dict[str, Path]:
    """Export dynamic monthly archive (monthly/index.json + monthly/YYYY-MM.json).

    Rows come from the fixed study snapshot (data/curated/anusawari_hourly/) plus, when present,
    hours built after the study window by `run_anusawari_curated.py --live`
    (data/curated_live/anusawari_hourly/). Snapshot rows win on overlap so the
    report window never changes.
    """
    snapshot_path = project_root / "data" / "curated" / "anusawari_hourly" / "anusawari_hourly.jsonl"
    live_path = project_root / "data" / "curated_live" / "anusawari_hourly" / "anusawari_hourly.jsonl"
    if not snapshot_path.exists():
        return {}

    rows_by_hour: Dict[Tuple[str, int], Dict[str, Any]] = {}
    for path in (live_path, snapshot_path):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                rows_by_hour[(r["dt"], int(r["hour"]))] = r

    by_month: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    all_rows: List[Dict[str, Any]] = [rows_by_hour[k] for k in sorted(rows_by_hour)]
    for r in all_rows:
        by_month[r["dt"][:7]].append(r)

    if not all_rows:
        return {}

    monthly_dir = out_dir / "monthly"
    monthly_dir.mkdir(parents=True, exist_ok=True)
    written: Dict[str, Path] = {}
    months_index: List[Dict[str, Any]] = []

    for month_id in sorted(by_month.keys(), reverse=True):
        m_rows = sorted(by_month[month_id], key=lambda x: (x["dt"], int(x["hour"])))
        distinct_days = sorted({r["dt"] for r in m_rows})

        timeline: List[Dict[str, Any]] = []
        daily_map: Dict[str, Dict[str, Any]] = {}

        for r in m_rows:
            d_str = r["dt"]
            hr = int(r["hour"])
            min_fb = round(float(r["min_freeboard_m"]), 3) if r.get("min_freeboard_m") is not None else None
            min_fb_cm = round(min_fb * 100.0, 1) if min_fb is not None else None
            data_status = "NORMAL" if min_fb is not None else "NO_DATA"
            tier = classify_risk_tier(min_fb, usable_for_freeboard=True)
            road_censored = bool(r.get("road_depth_censored"))
            max_road_cm = r.get("max_road_depth_cm")
            if road_censored:
                max_road_disp = "≥ 20 ซม."
            elif max_road_cm is not None:
                max_road_disp = f"{round(float(max_road_cm))} ซม."
            else:
                max_road_disp = None
            wet_codes = [
                c.strip()
                for c in (r.get("wet_sensor_codes") or "").split(",")
                if c.strip() and c.strip() != "TN.BKA.01"
            ]
            traffy_avail = bool(r["traffy_available"]) if "traffy_available" in r else True
            tot_rep = int(r.get("total_reports") or 0)
            fl_rep = int(r.get("flood_reports") or 0)

            timeline.append({
                "index": len(timeline),
                "dt": d_str,
                "hour": hr,
                "label_th": format_thai_hour_label(d_str, hr),
                "min_bank_msl": min_bank_msl,
                "min_freeboard_m": min_fb,
                "min_freeboard_cm": min_fb_cm,
                "risk_tier": tier,
                "data_status": data_status,
                "r1h_mm": r.get("r1h_mm"),
                "r3h_mm": r.get("r3h_mm"),
                "road_sensors_usable": int(r.get("road_sensors_usable") or 0),
                "road_sensors_wet_count": int(r.get("road_sensors_wet_count") or 0),
                "road_sensors_wet_10cm_count": int(r.get("road_sensors_wet_10cm_count") or 0),
                "max_road_depth_cm": max_road_cm,
                "max_road_depth_display": max_road_disp,
                "road_depth_censored": road_censored,
                "wet_sensor_codes": wet_codes,
                "traffy_available": traffy_avail,
                "total_reports": tot_rep,
                "flood_reports": fl_rep,
                "uncertain_reports": int(r.get("uncertain_reports") or 0),
            })

            da = daily_map.setdefault(d_str, {
                "dt": d_str,
                "label_th": format_thai_day_month(d_str),
                "hours_total": 0,
                "hours_overflow": 0,
                "hours_road_10cm": 0,
                "min_freeboard_cm": None,
                "max_road_depth_cm": 0.0,
                "road_depth_censored": False,
                "rainfall_sum_r1h_mm": 0.0,
                "traffy_available": False,
                "total_reports": 0,
                "flood_reports": 0,
            })
            da["hours_total"] += 1
            if min_fb is not None and min_fb <= 0.0:
                da["hours_overflow"] += 1
            if int(r.get("road_sensors_wet_10cm_count") or 0) >= 1:
                da["hours_road_10cm"] += 1
            if min_fb_cm is not None and (da["min_freeboard_cm"] is None or min_fb_cm < da["min_freeboard_cm"]):
                da["min_freeboard_cm"] = min_fb_cm
            if max_road_cm is not None and float(max_road_cm) > da["max_road_depth_cm"]:
                da["max_road_depth_cm"] = float(max_road_cm)
            if road_censored:
                da["road_depth_censored"] = True
            if r.get("r1h_mm") is not None:
                da["rainfall_sum_r1h_mm"] = round(da["rainfall_sum_r1h_mm"] + float(r["r1h_mm"]), 1)
            if traffy_avail:
                da["traffy_available"] = True
            da["total_reports"] += tot_rep
            da["flood_reports"] += fl_rep

        daily_summary = [daily_map[d] for d in distinct_days]
        highlight_days = [d for d in daily_summary if d["hours_overflow"] > 0 or d["hours_road_10cm"] > 0]
        n_hrs = len(timeline)
        completeness = {
            "canal_pct": round(sum(1 for h in timeline if h["min_freeboard_cm"] is not None) / n_hrs * 100.0, 1) if n_hrs else 0.0,
            "road_pct": round(sum(1 for h in timeline if h["road_sensors_usable"] > 0) / n_hrs * 100.0, 1) if n_hrs else 0.0,
            "rain_pct": round(sum(1 for h in timeline if h["r1h_mm"] is not None) / n_hrs * 100.0, 1) if n_hrs else 0.0,
            "traffy_days_available": sum(1 for d in daily_summary if d["traffy_available"]),
        }
        summary = {
            "overflow_hours": sum(d["hours_overflow"] for d in daily_summary),
            "road_10cm_hours": sum(d["hours_road_10cm"] for d in daily_summary),
            "highlight_days_count": len(highlight_days),
        }

        month_doc = {
            "month_id": month_id,
            "label_th": format_thai_month_year(month_id, full=False),
            "full_label_th": format_thai_month_year(month_id, full=True),
            "start_dt": distinct_days[0],
            "end_dt": distinct_days[-1],
            "total_days": len(distinct_days),
            "total_hours": n_hrs,
            "has_road_sensors": True,
            "has_hourly_rain": True,
            "completeness": completeness,
            "summary": summary,
            "monthly_house_impact": compute_monthly_house_impact(timeline),
            "highlight_days": highlight_days,
            "daily_summary": daily_summary,
            "timeline": timeline,
        }
        m_path = monthly_dir / f"{month_id}.json"
        m_path.write_text(json.dumps(month_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        written[f"monthly_{month_id}"] = m_path

        months_index.append({
            "id": month_id,
            "label_th": month_doc["label_th"],
            "full_label_th": month_doc["full_label_th"],
            "start_dt": month_doc["start_dt"],
            "end_dt": month_doc["end_dt"],
            "total_days": month_doc["total_days"],
            "total_hours": n_hrs,
            "completeness": completeness,
            "summary": summary,
        })

    latest_row = max(all_rows, key=lambda x: (x["dt"], int(x["hour"])))
    index_doc = {
        "schema_version": "1.0",
        "updated_at_bkk": exported_at_bkk,
        "latest_hour_bkk": latest_row.get("ts_bkk"),
        "latest_label_th": f"{format_thai_day_month(latest_row['dt'])} {int(latest_row['dt'][:4]) + 543} {int(latest_row['hour']):02d}:00",
        "default_month_id": months_index[0]["id"] if months_index else None,
        "months": months_index,
    }
    idx_path = monthly_dir / "index.json"
    idx_path.write_text(json.dumps(index_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    written["monthly_index"] = idx_path
    return written



if __name__ == "__main__":
    written = export_web_data()
    for name, path in written.items():
        print(f"[EXPORT] {name}: {path} ({path.stat().st_size:,} bytes)")
