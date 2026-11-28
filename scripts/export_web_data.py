"""Static-first web data exporter for TUAMYANG (Single-subdistrict Replay + What-If).

Reads scope from config/study_scope.json, risk tier thresholds from src/curated/thresholds.py,
paired station assignment from curated pipeline outputs (data/curated/khwaeng_hourly/),
and 10-minute waterlevel + daily rainfall from data/raw/thaiwater/.

Outputs compact JSON files to web/public/data/:
  - meta.json
  - station.json
  - replay_2026_09.json
  - khwaeng_map.json
  - dev_fixtures.json  (synthetic ANOMALY / NO_DATA test fixtures; dev-only in UI)
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.curated.thresholds import RISK_TIERS, classify_risk_tier

BKK = timezone(timedelta(hours=7))
UTC = timezone.utc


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
        "freeboard_cm": {k: round(percentile_linear(fbs_cm, v), 1) if percentile_linear(fbs_cm, v) is not None else None for k, v in pct_keys},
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
    ev_win = scope["event_window"]
    dates_bkk: List[str] = ev_win["dates_bkk"]
    base_win = scope["baseline_window"]
    min_rep = int(scope["min_sample_thresholds"]["min_reports_for_ratio"])
    min_hrs = int(scope["min_sample_thresholds"]["min_hours_for_summary"])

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

    # 2. Load raw 10-min waterlevel history for paired station (Sep 2026)
    wl_month = dates_bkk[0][:7]
    wl_hist_path = project_root / "data" / "raw" / "thaiwater" / "waterlevel" / f"dt={wl_month}-01" / f"waterlevel_hist_st{water_st_id}_{wl_month.replace('-', '_')}.json"
    wl_doc = json.loads(wl_hist_path.read_text(encoding="utf-8"))
    wl_slots = wl_doc.get("data", [])

    # 3. Baseline percentiles (1-23 Sep 2026 only, no 2022 backfill)
    baseline = compute_baseline_percentiles(
        wl_slots,
        start_date=base_win["start_date"],
        end_date=base_win["end_date"],
        expected_slots=int(base_win["expected_10min_slots"]),
        label_th=base_win["label_th"],
    )

    # 4. Event window 10-min slots (432 expected) & completeness
    ev_slots = [r for r in wl_slots if dates_bkk[0] <= r.get("datetime", "")[:10] <= dates_bkk[-1]]
    ev_valid_slots = [r for r in ev_slots if r.get("waterlevel_msl") is not None]
    ev_missing_slots = [r["datetime"] for r in ev_slots if r.get("waterlevel_msl") is None]
    expected_slots = int(ev_win["expected_10min_slots"])

    hourly_wl_pts: Dict[Tuple[str, int], List[float]] = defaultdict(list)
    hourly_fb_pts: Dict[Tuple[str, int], List[float]] = defaultdict(list)
    min_bank_msl = float(water_meta["min_bank_msl"])
    usable_fb = bool(water_meta.get("usable_for_freeboard", True))

    for r in ev_valid_slots:
        dt_str = r["datetime"]
        d_key = dt_str[:10]
        h_key = int(dt_str[11:13])
        wl_val = float(r["waterlevel_msl"])
        fb_val = float(r["diff_wl_bank_m"]) if r.get("diff_wl_bank_m") is not None else round(min_bank_msl - wl_val, 3)
        hourly_wl_pts[(d_key, h_key)].append(wl_val)
        hourly_fb_pts[(d_key, h_key)].append(fb_val)

    # 5. Load daily rainfall for paired rain station
    rain_hist_path = project_root / "data" / "raw" / "thaiwater" / "rain" / f"dt={wl_month}-01" / f"rain_monthly_st{rain_st_id}_{wl_month.replace('-', '_')}.json"
    rain_doc = json.loads(rain_hist_path.read_text(encoding="utf-8"))
    rain_by_date: Dict[str, Optional[float]] = {
        rec["date"]: rec.get("rainfall_daily_mm")
        for rec in rain_doc.get("data", [])
        if rec.get("date") in dates_bkk
    }

    # 6. Index curated Traffy reports by (dt, hour)
    curated_by_hour: Dict[Tuple[str, int], Dict[str, Any]] = {
        (r["dt"], int(r["hour"])): r for r in curated_rows
    }

    # 7. Build full 72-hour Bangkok grid (explicitly separating 0 reports from NO_DATA)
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
            "hours_total": 0,
            "hours_with_wl": 0,
            "hours_overflow": 0,
            "hours_zero_reports": 0,
            "min_freeboard_m": None,
            "max_waterlevel_msl": None,
            "rainfall_daily_mm": rain_by_date.get(d_str),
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

            timeline.append({
                "index": len(timeline),
                "dt": d_str,
                "hour": hr,
                "timestamp_bkk": local_dt.isoformat(),
                "timestamp_utc": utc_dt.isoformat().replace("+00:00", "Z"),
                "label_th": f"{int(d_str[8:10])} ก.ย. {hr:02d}:00",
                "readings_count": readings_count,
                "avg_waterlevel_msl": avg_wl,
                "max_waterlevel_msl": max_wl,
                "min_bank_msl": min_bank_msl,
                "min_freeboard_m": min_fb,
                "min_freeboard_cm": min_fb_cm,
                "risk_tier": tier,
                "data_status": data_status,
                "rainfall_daily_mm": rain_by_date.get(d_str),
                "total_reports": tot_rep,
                "flood_reports": fl_rep,
                "uncertain_reports": unc_rep,
                "non_flood_reports": nf_rep,
            })

            # Update tier stats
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

            # Update daily stats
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

    tier_summary = {k: finalize_bucket(v) for k, v in tier_agg.items()}
    daily_summary = [finalize_bucket(daily_agg[d]) for d in dates_bkk]

    # Overflow vs Non-overflow (WATCH + HIGH_ALERT + NORMAL, excluding NO_TELEMETRY)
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

    # Peak overflow hour computed from data (never hardcoded)
    valid_hours = [h for h in timeline if h["min_freeboard_m"] is not None]
    worst_hour = min(valid_hours, key=lambda h: h["min_freeboard_m"])
    first_overflow = next((h for h in valid_hours if h["min_freeboard_m"] <= 0.0), None)

    exported_at_bkk = datetime.now(BKK).isoformat(timespec="seconds")

    # Write 1: meta.json
    meta_doc = {
        "schema_version": "4.0",
        "exported_at_bkk": exported_at_bkk,
        "scope": {
            "khwaeng": khwaeng,
            "khet": khet,
            "corridor": scope["corridor"],
            "banner_text": f"ครอบคลุมเฉพาะแขวง{khwaeng} เขต{khet} ({scope['corridor']}) — เหตุการณ์ 24–26 ก.ย. 2569 (เวลาไทย) พื้นที่อื่นยังไม่มีข้อมูล",
            "station_location_note": scope["station_location_note"],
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
        "risk_tiers": RISK_TIERS,
        "min_sample_thresholds": scope["min_sample_thresholds"],
        "waterlevel_aggregation_method": "ใช้ค่าระยะพ้นตลิ่งต่ำสุดในแต่ละชั่วโมง: min(min_bank_msl - waterlevel_msl) จากข้อมูลทุก 10 นาทีที่มีค่าในชั่วโมงนั้น (สูงสุด 6 ช่อง/ชม.) ตรงตาม src/curated/builder.py",
        "rain_daily_note": "ค่าฝนรายวันมาจาก ThaiWater /rain_monthly_graph (ระบุเฉพาะวันที่ YYYY-MM-DD ยังไม่ยืนยันเวลาตัดรอบวัน จึงแสดงเพื่อบริบทเท่านั้นและไม่สรุประยะเวลาหน่วงฝน→น้ำ)",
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

    # Write 3: replay_2026_09.json
    replay_doc = {
        "khwaeng": khwaeng,
        "khet": khet,
        "station_id": water_st_id,
        "timezone": scope["timezone"],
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
        "tier_summary": tier_summary,
        "overflow_vs_non_overflow": overflow_vs_non_overflow,
        "daily_summary": daily_summary,
        "timeline": timeline,
    }

    # Write 4: khwaeng_map.json
    khwaeng_map_doc = {
        "khwaeng": khwaeng,
        "khet": khet,
        "corridor": scope["corridor"],
        "station_location_note": scope["station_location_note"],
        "station": {
            "api_station_id": water_st_id,
            "station_name_th": water_meta["station_name_th"],
            "canal_name_th": water_meta["river_name_th"],
            "latitude": water_meta["latitude"],
            "longitude": water_meta["longitude"],
            "reference_radius_km": 2.0,
        },
        "report_centroid": {
            "latitude": pairing["khwaeng_center_latitude"],
            "longitude": pairing["khwaeng_center_longitude"],
            "note": "พิกัดเฉลี่ยของรายงาน Traffy Fondue ในแขวงอนุสาวรีย์ (ไม่ใช่ตำแหน่งสถานี)",
        },
    }

    # Write 5: dev_fixtures.json (synthetic test fixtures, dev-only in UI)
    dev_fixtures_doc = {
        "is_synthetic_test_fixture": True,
        "warning_th": "ข้อมูลสังเคราะห์สำหรับทดสอบระบบเท่านั้น (Dev-Only) ไม่ใช่ข้อมูลจริงของแขวงอนุสาวรีย์",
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
                "reason_th": "จำลองกรณีเซ็นเซอร์วัดระดับน้ำผิดฐานอ้างอิง — ระบบต้องล็อกฉาก 3D และไม่คำนวณระดับความเสี่ยงน้ำท่วมอัตโนมัติ",
            },
            {
                "id": "SYNTHETIC_NO_DATA",
                "label_th": "ทดสอบสถานะ: ไม่มีข้อมูลโทรมาตร (NO_DATA)",
                "data_status": "NO_DATA",
                "risk_tier": "NO_TELEMETRY",
                "usable_for_freeboard": True,
                "min_freeboard_m": None,
                "min_freeboard_cm": None,
                "quality_flag": "NO_TELEMETRY",
                "reason_th": "จำลองกรณีขาดสัญญาณโทรมาตร — ระบบต้องล็อกฉาก 3D และห้ามเดาค่าระดับน้ำเป็น 0",
            },
        ],
    }

    outputs = {
        "meta": out_dir / "meta.json",
        "station": out_dir / "station.json",
        "replay": out_dir / "replay_2026_09.json",
        "khwaeng_map": out_dir / "khwaeng_map.json",
        "dev_fixtures": out_dir / "dev_fixtures.json",
    }
    payloads = {
        "meta": meta_doc,
        "station": station_doc,
        "replay": replay_doc,
        "khwaeng_map": khwaeng_map_doc,
        "dev_fixtures": dev_fixtures_doc,
    }
    for key, path in outputs.items():
        path.write_text(json.dumps(payloads[key], ensure_ascii=False, indent=2), encoding="utf-8")

    return outputs


if __name__ == "__main__":
    written = export_web_data()
    for name, path in written.items():
        print(f"[EXPORT] {name}: {path} ({path.stat().st_size:,} bytes)")
