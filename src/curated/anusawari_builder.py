"""Curated Study-Area Tables for Khwaeng Anusawari (Issue #24).

Owner: Nustapark (@nustapark6709650334)

Builds three curated tables under data/curated/:
1. anusawari_hourly:
   - 1 row = 1 Bangkok hour from 2026-09-29 15:00 to 2026-11-28 23:00 (including hours with no events).
   - Rain: r1h, r3h, r24h from POPNIX station "1" (BKK021 Khlong Ladprao Wat Bang Bua) as primary;
     falls back to nearest station with usable=True and non-null r1h when station "1" has no reading
     (records station code and distance in km).
   - Canal: waterlevel and freeboard of BKK021 (station 1) from ThaiWater pipeline.
   - Roads: sensors_usable (count of Anusawari sensors with usable=True and non-null depth in that hour),
     sensors_wet_count (depth_cm >= 1), max_depth_cm, max_road_depth_cm (excluding tunnel TN.BKA.01),
     tunnel_depth_cm (TN.BKA.01 only), depth_censored (max_depth_cm >= 20). Never averages depth_cm.
   - Traffy: total_reports, flood_reports, non_flood_reports, uncertain_reports inside Anusawari polygon.
2. flood_events:
   - 1 row = 1 standing-water episode (wet hours separated by > 3 hours start a new event).
   - Includes start/end timestamps, duration_hours, wet_hours_count, max_depth_cm, depth_censored,
     rain accumulated before start and peak rain during event, canal freeboard at start and minimum,
     and start_censored=True for Event 1 (2026-09-29 15:00 - 2026-10-02 18:00).
3. traffy_sensor_coverage:
   - 1 row = 1 flood complaint in Khwaeng Anusawari (no complaint text or personal data).
   - Includes distance in meters to nearest Anusawari sensor, sensor status at report hour and within +-1h
     (wet / dry / no_data), and khwaeng-wide sensor status within +-1h.
"""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from scripts.build_reference_spatial import (
    _point_in_single_polygon,
    haversine_km,
    parse_wkt_polygons,
)
from src.curated.thresholds import classify_risk_tier
from src.validation.rules import POPNIX_DEPTH_CEILING_CM

BKK = timezone(timedelta(hours=7))
STUDY_KHWAENG = "อนุสาวรีย์"
STUDY_KHET = "บางเขน"
STUDY_KHWAENG_CODE = "TH100502"
PRIMARY_WATER_STATION_ID = 1  # BKK021 Khlong Ladprao Wat Bang Bua
PRIMARY_RAIN_STATION_CODE = "1"
BKK021_LAT = 13.85402
BKK021_LON = 100.58746
BKK021_MIN_BANK_MSL = 2.20
TUNNEL_SENSOR_CODE = "TN.BKA.01"

DEFAULT_START_TS_BKK = "2026-09-29 15:00"
DEFAULT_END_TS_BKK = "2026-11-27 23:00"
HOTSPOT_GRID_DEG = 0.003
PUBLIC_DISTANCE_STEP_M = 50
EVENT_GAP_HOURS_THRESHOLD = 3


def _parse_hour_bkk(ts_str: str) -> datetime:
    """Parse 'YYYY-MM-DD HH:MM' or ISO string into a Bangkok hour-aligned datetime."""
    clean = ts_str.strip().replace("T", " ")
    dt = datetime.strptime(clean[:13], "%Y-%m-%d %H")
    return dt.replace(minute=0, second=0, microsecond=0, tzinfo=BKK)


def _format_depth_display(depth_cm: Optional[float]) -> Optional[str]:
    if depth_cm is None:
        return None
    if depth_cm >= POPNIX_DEPTH_CEILING_CM:
        return "≥ 20 ซม."
    val = int(depth_cm) if float(depth_cm).is_integer() else round(float(depth_cm), 1)
    return f"{val} ซม."


def _public_coverage_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """Keep the comparison fields at hour and grid-cell resolution."""
    lat = row["grid_latitude"] if "grid_latitude" in row else row["latitude"]
    lon = row["grid_longitude"] if "grid_longitude" in row else row["longitude"]
    distance_m = round(row["nearest_sensor_dist_m"] / PUBLIC_DISTANCE_STEP_M) * PUBLIC_DISTANCE_STEP_M
    return {
        "report_date_bkk": row["report_date_bkk"],
        "report_hour_bkk": row["report_hour_bkk"],
        "khwaeng": row["khwaeng"],
        "khet": row["khet"],
        "grid_latitude": round(round(lat / HOTSPOT_GRID_DEG) * HOTSPOT_GRID_DEG, 3),
        "grid_longitude": round(round(lon / HOTSPOT_GRID_DEG) * HOTSPOT_GRID_DEG, 3),
        "address_has_anusawari": row["address_has_anusawari"],
        "nearest_sensor_code": row["nearest_sensor_code"],
        "nearest_sensor_dist_m": distance_m,
        "is_beyond_500m": row["is_beyond_500m"],
        "nearest_sensor_status_at_report": row["nearest_sensor_status_at_report"],
        "nearest_sensor_depth_cm_at_report": row["nearest_sensor_depth_cm_at_report"],
        "nearest_sensor_status_pm1h": row["nearest_sensor_status_pm1h"],
        "nearest_sensor_max_depth_cm_pm1h": row["nearest_sensor_max_depth_cm_pm1h"],
        "khwaeng_sensor_status_at_report": row["khwaeng_sensor_status_at_report"],
        "khwaeng_sensor_status_pm1h": row["khwaeng_sensor_status_pm1h"],
        "khwaeng_max_depth_cm_pm1h": row["khwaeng_max_depth_cm_pm1h"],
        "khwaeng_max_depth_display_pm1h": row["khwaeng_max_depth_display_pm1h"],
    }


class AnusawariCuratedBuilder:
    """Builds Issue #24 curated study-area datasets for Khwaeng Anusawari."""

    def __init__(
        self,
        base_dir: Optional[Path] = None,
        reference_dir: Optional[Path] = None,
        data_dir: Optional[Path] = None,
        output_dir: Optional[Path] = None,
    ):
        self.base_dir = Path(base_dir or Path(__file__).resolve().parent.parent.parent)
        self.ref_dir = Path(reference_dir or self.base_dir / "reference")
        self.data_dir = Path(data_dir or self.base_dir / "data")
        self.trusted_dir = self.data_dir / "trusted"
        self.raw_dir = self.data_dir / "raw"
        self.incoming_dir = self.data_dir / "incoming"
        self.out_dir = Path(output_dir or self.data_dir / "curated")

        self.anusawari_polygons = self._load_anusawari_polygons()
        self.all_sensors_meta = self._load_or_build_sensor_khwaeng_map()
        self.anusawari_sensors = {
            code: meta
            for code, meta in sorted(self.all_sensors_meta.items())
            if meta.get("khwaeng") == STUDY_KHWAENG
        }

    def _load_anusawari_polygons(self) -> List[List[List[Tuple[float, float]]]]:
        boundaries_csv = self.ref_dir / "khwaeng_boundaries.csv"
        if not boundaries_csv.exists():
            raise FileNotFoundError(f"Missing khwaeng boundaries file: {boundaries_csv}")
        with open(boundaries_csv, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row.get("name_th") == STUDY_KHWAENG or row.get("khwaeng_code") == STUDY_KHWAENG_CODE:
                    return parse_wkt_polygons(row["wkt"])
        raise ValueError(f"Could not find {STUDY_KHWAENG} ({STUDY_KHWAENG_CODE}) in {boundaries_csv}")

    def is_point_in_anusawari(self, lat: Optional[float], lon: Optional[float]) -> bool:
        if lat is None or lon is None:
            return False
        try:
            lat_f, lon_f = float(lat), float(lon)
        except (ValueError, TypeError):
            return False
        return any(_point_in_single_polygon(lon_f, lat_f, poly) for poly in self.anusawari_polygons)

    def _load_or_build_sensor_khwaeng_map(self) -> Dict[str, Dict[str, Any]]:
        """Load reference/popnix_sensor_khwaeng.csv if present, or build it via point-in-polygon."""
        sensor_csv = self.ref_dir / "popnix_sensor_khwaeng.csv"
        if sensor_csv.exists():
            out: Dict[str, Dict[str, Any]] = {}
            with open(sensor_csv, "r", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    # Schema from #23 (scripts/build_reference_spatial.py): sensor_code, sensor_type
                    code = row.get("sensor_code") or row["code"]
                    if str(row.get("kind", "")).isdigit():
                        kind = int(row["kind"])
                    elif row.get("sensor_type"):
                        kind = 2 if row["sensor_type"] == "tunnel" else 1
                    else:
                        kind = 2 if code.startswith("TN.") else 1
                    out[code] = {
                        "code": code,
                        "name": row.get("name", ""),
                        "road": row.get("road", ""),
                        "kind": kind,
                        "lat": float(row["lat"]),
                        "lng": float(row["lng"]),
                        "khwaeng_code": row.get("khwaeng_code", ""),
                        "khwaeng": row.get("khwaeng", ""),
                        "khet": row.get("khet", ""),
                        "source_district": row.get("source_district", ""),
                    }
            if out:
                return out

        # Build from latest POPNIX roads envelope or raw snapshot + khwaeng_boundaries.csv
        boundaries_csv = self.ref_dir / "khwaeng_boundaries.csv"
        parsed_wards = []
        with open(boundaries_csv, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                parsed_wards.append((
                    row["khwaeng_code"],
                    row["name_th"],
                    row["khet"],
                    parse_wkt_polygons(row["wkt"]),
                ))

        sensor_records: List[Dict[str, Any]] = []
        raw_snaps = sorted((self.raw_dir / "popnix" / "roads").rglob("snapshot_*.json")) if (self.raw_dir / "popnix" / "roads").exists() else []
        inc_roads = sorted((self.incoming_dir / "popnix").rglob("popnix_roads_*.json")) if (self.incoming_dir / "popnix").exists() else []

        if raw_snaps:
            doc = json.loads(raw_snaps[-1].read_text(encoding="utf-8"))
            sensor_records = doc.get("roads", [])
        elif inc_roads:
            doc = json.loads(inc_roads[-1].read_text(encoding="utf-8"))
            sensor_records = doc.get("data", [])
        else:
            fixture_path = self.base_dir / "tests" / "fixtures" / "popnix" / "popnix_roads_2026-10-03.json"
            if fixture_path.exists():
                doc = json.loads(fixture_path.read_text(encoding="utf-8"))
                sensor_records = doc.get("data", [])

        out_map: Dict[str, Dict[str, Any]] = {}
        csv_rows: List[Dict[str, Any]] = []
        for s in sorted(sensor_records, key=lambda x: str(x.get("code", ""))):
            code = str(s["code"])
            lat = float(s["lat"])
            lng = float(s["lng"])
            kind = int(s["kind"]) if s.get("kind") is not None else (2 if code.startswith("TN.") else 1)
            matched_code, matched_khwaeng, matched_khet = "", "", ""
            for kcode, kth, khet, polys in parsed_wards:
                if any(_point_in_single_polygon(lng, lat, poly) for poly in polys):
                    matched_code, matched_khwaeng, matched_khet = kcode, kth, khet
                    break
            entry = {
                "code": code,
                "name": s.get("name") or "",
                "road": s.get("road") or "",
                "kind": kind,
                "lat": lat,
                "lng": lng,
                "khwaeng_code": matched_code,
                "khwaeng": matched_khwaeng,
                "khet": matched_khet,
                "source_district": s.get("district") or "",
            }
            out_map[code] = entry
            csv_rows.append(entry)

        if csv_rows and not sensor_csv.exists():
            sensor_csv.parent.mkdir(parents=True, exist_ok=True)
            with open(sensor_csv, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
                writer.writeheader()
                writer.writerows(csv_rows)

        return out_map

    def _generate_hourly_grid(
        self,
        start_ts_bkk: str = DEFAULT_START_TS_BKK,
        end_ts_bkk: str = DEFAULT_END_TS_BKK,
    ) -> List[datetime]:
        cur = _parse_hour_bkk(start_ts_bkk)
        end = _parse_hour_bkk(end_ts_bkk)
        hours: List[datetime] = []
        while cur <= end:
            hours.append(cur)
            cur += timedelta(hours=1)
        return hours

    def load_bkk021_waterlevel_hourly(self, dates: List[str]) -> Dict[Tuple[str, int], Dict[str, Any]]:
        """Load hourly canal waterlevel & freeboard for Station 1 (BKK021)."""
        dedup_points: Dict[int, Tuple[str, Dict[str, Any]]] = {}
        months_needed = sorted(set(d[:7] for d in dates))

        # 1. Monthly historical backfill from raw/thaiwater/waterlevel/
        for ym in months_needed:
            hist_file = (
                self.raw_dir
                / "thaiwater"
                / "waterlevel"
                / f"dt={ym}-01"
                / f"waterlevel_hist_st{PRIMARY_WATER_STATION_ID}_{ym.replace('-', '_')}.json"
            )
            if not hist_file.exists():
                continue
            doc = json.loads(hist_file.read_text(encoding="utf-8"))
            created_at = doc.get("created_at_utc", "")
            for rec in doc.get("data", []):
                dt_str = rec.get("datetime", "")
                if len(dt_str) < 16 or dt_str[:10] not in dates:
                    continue
                val = rec.get("waterlevel_msl")
                if val is None:
                    continue
                dt_obj = datetime.strptime(dt_str[:16], "%Y-%m-%d %H:%M").replace(tzinfo=BKK)
                epoch = int(rec.get("timestamp_epoch") or dt_obj.timestamp())
                wl_f = float(val)
                mb_f = float(rec.get("min_bank_msl") or BKK021_MIN_BANK_MSL)
                fb_f = float(rec["diff_wl_bank_m"]) if rec.get("diff_wl_bank_m") is not None else round(mb_f - wl_f, 3)
                dedup_points[epoch] = (f"0_{created_at}", {
                    "dt": dt_str[:10],
                    "hour": int(dt_str[11:13]),
                    "waterlevel_msl": wl_f,
                    "min_bank_msl": mb_f,
                    "freeboard_m": fb_f,
                    "usable_for_freeboard": bool(rec.get("usable_for_freeboard", True)),
                })

        # 2. Trusted live waterlevel batches (if any)
        wl_trusted_dir = self.trusted_dir / "waterlevel"
        if wl_trusted_dir.exists():
            for d in dates:
                day_dir = wl_trusted_dir / f"dt={d}"
                if not day_dir.exists():
                    continue
                for p in sorted(day_dir.glob("*.jsonl")):
                    for line in p.read_text(encoding="utf-8").split("\n"):
                        if not line.strip():
                            continue
                        rec = json.loads(line)
                        if rec.get("api_station_id") != PRIMARY_WATER_STATION_ID:
                            continue
                        dt_str = rec.get("waterlevel_datetime", "")
                        val = rec.get("waterlevel_msl")
                        if len(dt_str) < 16 or dt_str[:10] not in dates or val is None:
                            continue
                        dt_obj = datetime.strptime(dt_str[:16], "%Y-%m-%d %H:%M").replace(tzinfo=BKK)
                        epoch = int(rec.get("timestamp_epoch") or dt_obj.timestamp())
                        wl_f = float(val)
                        mb_f = float(rec.get("min_bank_msl") or BKK021_MIN_BANK_MSL)
                        fb_f = float(rec["diff_wl_bank_m"]) if rec.get("diff_wl_bank_m") is not None else round(mb_f - wl_f, 3)
                        sort_key = f"1_{rec.get('ingested_at_utc', '')}_{rec.get('batch_id', '')}"
                        prev = dedup_points.get(epoch)
                        if prev is None or sort_key >= prev[0]:
                            dedup_points[epoch] = (sort_key, {
                                "dt": dt_str[:10],
                                "hour": int(dt_str[11:13]),
                                "waterlevel_msl": wl_f,
                                "min_bank_msl": mb_f,
                                "freeboard_m": fb_f,
                                "usable_for_freeboard": bool(rec.get("usable_for_freeboard", True)),
                            })

        hourly_buckets: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
        for _epoch, (_sk, pt) in dedup_points.items():
            hourly_buckets[(pt["dt"], pt["hour"])].append(pt)

        out: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for (d_str, hr), pts in hourly_buckets.items():
            wls = [p["waterlevel_msl"] for p in pts]
            fbs = [p["freeboard_m"] for p in pts]
            min_bank = pts[-1]["min_bank_msl"]
            usable = all(p["usable_for_freeboard"] for p in pts)
            avg_wl = round(sum(wls) / len(wls), 3)
            max_wl = round(max(wls), 3)
            min_fb = round(min(fbs), 3) if usable else None
            out[(d_str, hr)] = {
                "water_readings_count": len(wls),
                "avg_waterlevel_msl": avg_wl,
                "max_waterlevel_msl": max_wl,
                "min_bank_msl": min_bank,
                "min_freeboard_m": min_fb,
                "is_overflow": bool(usable and min_fb is not None and min_fb <= 0.0),
                "risk_tier": classify_risk_tier(min_fb, usable_for_freeboard=usable),
            }
        return out

    def load_popnix_rain_hourly(self, dates: List[str]) -> Dict[Tuple[str, int], Dict[str, Any]]:
        """Load POPNIX hourly rain from trusted/popnix_rain, primary station '1' (BKK021),
        with nearest usable station fallback when station '1' is missing or null.
        """
        by_hour_station: Dict[Tuple[str, int, str], Tuple[str, Dict[str, Any]]] = {}
        rain_dir = self.trusted_dir / "popnix_rain"
        if rain_dir.exists():
            for d in dates:
                day_dir = rain_dir / f"dt={d}"
                if not day_dir.exists():
                    continue
                for p in sorted(day_dir.glob("*.jsonl")):
                    for line in p.read_text(encoding="utf-8").split("\n"):
                        if not line.strip():
                            continue
                        rec = json.loads(line)
                        if not rec.get("usable", False):
                            continue
                        ts_bkk = rec.get("ts_bkk", "")
                        if len(ts_bkk) < 13:
                            continue
                        d_str = ts_bkk[:10]
                        hr = int(ts_bkk[11:13])
                        code = str(rec.get("code", ""))
                        sort_key = f"{rec.get('ingested_at_utc', '')}_{rec.get('batch_id', '')}"
                        key = (d_str, hr, code)
                        prev = by_hour_station.get(key)
                        if prev is None or sort_key >= prev[0]:
                            by_hour_station[key] = (sort_key, rec)

        hourly_candidates: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
        for (d_str, hr, _code), (_sk, rec) in by_hour_station.items():
            hourly_candidates[(d_str, hr)].append(rec)

        out: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for (d_str, hr), candidates in hourly_candidates.items():
            primary = next(
                (r for r in candidates if str(r.get("code")) == PRIMARY_RAIN_STATION_CODE and r.get("r1h") is not None),
                None,
            )
            if primary is not None:
                chosen = primary
                dist_km = 0.0
                is_fallback = False
            else:
                with_val = [
                    r for r in candidates
                    if r.get("r1h") is not None and r.get("lat") is not None and r.get("lng") is not None
                ]
                if not with_val:
                    continue
                chosen = min(
                    with_val,
                    key=lambda r: (
                        haversine_km(BKK021_LAT, BKK021_LON, float(r["lat"]), float(r["lng"])),
                        str(r.get("code", "")),
                    ),
                )
                dist_km = round(
                    haversine_km(BKK021_LAT, BKK021_LON, float(chosen["lat"]), float(chosen["lng"])),
                    2,
                )
                is_fallback = True

            out[(d_str, hr)] = {
                "rain_station_code": str(chosen.get("code")),
                "rain_station_name": chosen.get("name") or "",
                "rain_station_dist_km": dist_km,
                "rain_is_fallback": is_fallback,
                "r1h_mm": float(chosen["r1h"]) if chosen.get("r1h") is not None else None,
                "r3h_mm": float(chosen["r3h"]) if chosen.get("r3h") is not None else None,
                "r24h_mm": float(chosen["r24h"]) if chosen.get("r24h") is not None else None,
            }
        return out

    def load_popnix_roads_anusawari(
        self, dates: List[str]
    ) -> Tuple[
        Dict[Tuple[str, int], Dict[str, Any]],
        Dict[Tuple[str, int, str], Dict[str, Any]],
    ]:
        """Load POPNIX road sensor 10-min rows for the 7 Anusawari sensors from trusted/popnix_roads.
        Only rows with usable=True are used; null is never converted to 0.
        Returns:
          - hourly_agg: (dt, hour) -> aggregated road sensor metrics
          - sensor_hour_map: (dt, hour, sensor_code) -> per-sensor hourly summary
        """
        anu_codes = set(self.anusawari_sensors.keys())
        dedup_slots: Dict[Tuple[str, int], Tuple[str, Dict[str, Any]]] = {}
        roads_dir = self.trusted_dir / "popnix_roads"
        if roads_dir.exists():
            for d in dates:
                day_dir = roads_dir / f"dt={d}"
                if not day_dir.exists():
                    continue
                for p in sorted(day_dir.glob("*.jsonl")):
                    for line in p.read_text(encoding="utf-8").split("\n"):
                        if not line.strip():
                            continue
                        rec = json.loads(line)
                        code = str(rec.get("code", ""))
                        if code not in anu_codes:
                            continue
                        epoch = int(rec["timestamp_epoch"])
                        sort_key = f"{rec.get('ingested_at_utc', '')}_{rec.get('batch_id', '')}"
                        key = (code, epoch)
                        prev = dedup_slots.get(key)
                        if prev is None or sort_key >= prev[0]:
                            dedup_slots[key] = (sort_key, rec)

        by_hour_sensor: Dict[Tuple[str, int, str], List[Dict[str, Any]]] = defaultdict(list)
        for (code, _epoch), (_sk, rec) in dedup_slots.items():
            ts_bkk = rec.get("ts_bkk", "")
            if len(ts_bkk) < 13:
                continue
            d_str = ts_bkk[:10]
            if d_str not in dates:
                continue
            hr = int(ts_bkk[11:13])
            by_hour_sensor[(d_str, hr, code)].append(rec)

        sensor_hour_map: Dict[Tuple[str, int, str], Dict[str, Any]] = {}
        for (d_str, hr, code), slots in by_hour_sensor.items():
            usable_non_null = [
                float(s["depth_cm"])
                for s in slots
                if s.get("usable", False) and s.get("depth_cm") is not None
            ]
            if usable_non_null:
                max_d = max(usable_non_null)
                wet_slots = sum(1 for v in usable_non_null if v >= 1.0)
                sensor_hour_map[(d_str, hr, code)] = {
                    "has_usable_reading": True,
                    "readings_count": len(usable_non_null),
                    "max_depth_cm": max_d,
                    "is_wet": max_d >= 1.0,
                    "is_wet_10cm": max_d >= 10.0,
                    "depth_censored": max_d >= POPNIX_DEPTH_CEILING_CM,
                    "wet_slots_count": wet_slots,
                }
            else:
                sensor_hour_map[(d_str, hr, code)] = {
                    "has_usable_reading": False,
                    "readings_count": 0,
                    "max_depth_cm": None,
                    "is_wet": False,
                    "is_wet_10cm": False,
                    "depth_censored": False,
                    "wet_slots_count": 0,
                }

        hourly_agg: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for d_str in dates:
            for hr in range(24):
                usable_sensors = 0
                road_usable_sensors = 0
                wet_sensors = 0
                wet_10cm_sensors = 0
                road_wet_sensors = 0
                road_wet_10cm_sensors = 0
                all_depths: List[float] = []
                road_depths: List[float] = []
                tunnel_depth: Optional[float] = None
                wet_codes: List[str] = []

                for code in sorted(anu_codes):
                    sh = sensor_hour_map.get((d_str, hr, code))
                    if not sh or not sh["has_usable_reading"]:
                        continue
                    d_val = float(sh["max_depth_cm"])
                    usable_sensors += 1
                    all_depths.append(d_val)
                    if d_val >= 1.0:
                        wet_sensors += 1
                        wet_codes.append(code)
                    if d_val >= 10.0:
                        wet_10cm_sensors += 1

                    if code == TUNNEL_SENSOR_CODE:
                        tunnel_depth = d_val
                    else:
                        road_usable_sensors += 1
                        road_depths.append(d_val)
                        if d_val >= 1.0:
                            road_wet_sensors += 1
                        if d_val >= 10.0:
                            road_wet_10cm_sensors += 1

                max_depth = max(all_depths) if all_depths else None
                max_road_depth = max(road_depths) if road_depths else None
                hourly_agg[(d_str, hr)] = {
                    "sensors_total_in_khwaeng": len(anu_codes),
                    "sensors_usable": usable_sensors,
                    "road_sensors_usable": road_usable_sensors,
                    "sensors_wet_count": wet_sensors,
                    "sensors_wet_10cm_count": wet_10cm_sensors,
                    "road_sensors_wet_count": road_wet_sensors,
                    "road_sensors_wet_10cm_count": road_wet_10cm_sensors,
                    "max_depth_cm": max_depth,
                    "max_depth_display": _format_depth_display(max_depth),
                    "max_road_depth_cm": max_road_depth,
                    "max_road_depth_display": _format_depth_display(max_road_depth),
                    "tunnel_depth_cm": tunnel_depth,
                    "tunnel_depth_display": _format_depth_display(tunnel_depth),
                    "depth_censored": bool(max_depth is not None and max_depth >= POPNIX_DEPTH_CEILING_CM),
                    "road_depth_censored": bool(
                        max_road_depth is not None and max_road_depth >= POPNIX_DEPTH_CEILING_CM
                    ),
                    "wet_sensor_codes": ",".join(wet_codes),
                }

        return hourly_agg, sensor_hour_map

    def load_traffy_anusawari(
        self,
        dates: List[str],
        start_dt: datetime,
        end_dt: datetime,
    ) -> Tuple[Dict[Tuple[str, int], Dict[str, int]], List[Dict[str, Any]], Dict[str, int]]:
        """Load Traffy reports for requested dates and match to Khwaeng Anusawari via Point-in-Polygon.
        Also tracks address-text match counts for comparison in Q2.
        """
        dedup_reports: Dict[str, Dict[str, Any]] = {}
        available_dates: set[str] = set()
        traffy_trusted_dir = self.trusted_dir / "traffy"
        traffy_inc_dir = self.incoming_dir / "traffy"

        for d in dates:
            t_dir = traffy_trusted_dir / f"dt={d}"
            t_files = sorted(t_dir.glob("*.jsonl")) if t_dir.exists() else []
            i_file = traffy_inc_dir / f"dt={d}" / f"traffy_{d}.json"
            if t_files:
                available_dates.add(d)
                for t_file in t_files:
                    for line in t_file.read_text(encoding="utf-8").split("\n"):
                        if not line.strip():
                            continue
                        r = json.loads(line)
                        tid = r.get("ticket_id")
                        if tid:
                            dedup_reports[tid] = r
            elif i_file.exists():
                available_dates.add(d)
                doc = json.loads(i_file.read_text(encoding="utf-8"))
                for r in doc.get("data", []):
                    tid = r.get("ticket_id")
                    if tid:
                        dedup_reports[tid] = r

        hourly_counts: Dict[Tuple[str, int], Dict[str, int]] = defaultdict(
            lambda: {
                "total_reports": 0,
                "flood_reports": 0,
                "non_flood_reports": 0,
                "uncertain_reports": 0,
                "address_flood_reports": 0,
            }
        )
        flood_reports_list: List[Dict[str, Any]] = []
        comparison_stats = {
            "pip_total_reports": 0,
            "pip_flood_reports": 0,
            "address_total_reports": 0,
            "address_flood_reports": 0,
            "pip_flood_missing_address_khwaeng": 0,
            "traffy_available_dates": sorted(available_dates),
        }

        start_epoch = int(start_dt.timestamp())
        end_epoch_exclusive = int((end_dt + timedelta(hours=1)).timestamp())

        for r in sorted(dedup_reports.values(), key=lambda x: (x.get("timestamp_epoch", 0), x.get("ticket_id", ""))):
            epoch = r.get("timestamp_epoch")
            if epoch is None or not (start_epoch <= int(epoch) < end_epoch_exclusive):
                continue
            d_str = r.get("report_date_bkk")
            hr = int(r.get("report_hour_bkk", 0))
            lat = r.get("latitude")
            lon = r.get("longitude")
            addr = str(r.get("address") or "")

            in_pip = self.is_point_in_anusawari(lat, lon)
            in_addr = bool(re.search(r"แขวง\s*อนุสาวรีย์", addr))
            is_fl = r.get("is_flood_report") is True
            cls_name = r.get("flood_classification")

            if in_addr:
                comparison_stats["address_total_reports"] += 1
                if is_fl:
                    comparison_stats["address_flood_reports"] += 1
                    hourly_counts[(d_str, hr)]["address_flood_reports"] += 1

            if not in_pip:
                continue

            comparison_stats["pip_total_reports"] += 1
            bucket = hourly_counts[(d_str, hr)]
            bucket["total_reports"] += 1
            if is_fl:
                bucket["flood_reports"] += 1
                comparison_stats["pip_flood_reports"] += 1
                if not in_addr:
                    comparison_stats["pip_flood_missing_address_khwaeng"] += 1
                flood_reports_list.append({
                    "ticket_id": r["ticket_id"],
                    "reported_at_bkk": r.get("reported_at_bkk"),
                    "timestamp_epoch": int(epoch),
                    "report_date_bkk": d_str,
                    "report_hour_bkk": hr,
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "address_has_anusawari": in_addr,
                })
            elif cls_name == "uncertain" or r.get("is_flood_report") is None:
                bucket["uncertain_reports"] += 1
            else:
                bucket["non_flood_reports"] += 1

        return hourly_counts, flood_reports_list, comparison_stats

    def build_all(
        self,
        start_ts_bkk: str = DEFAULT_START_TS_BKK,
        end_ts_bkk: str = DEFAULT_END_TS_BKK,
        prefer_trusted: bool = True,
    ) -> Dict[str, Any]:
        """Build all three Issue #24 curated tables from trusted/ partitions if present,
        or fall back to committed data/curated/ tables in clean CI environments.
        """
        has_trusted_popnix = (self.trusted_dir / "popnix_roads").exists() and any(
            (self.trusted_dir / "popnix_roads").rglob("*.jsonl")
        )
        default_window = start_ts_bkk == DEFAULT_START_TS_BKK and end_ts_bkk == DEFAULT_END_TS_BKK
        if not prefer_trusted and not default_window:
            raise ValueError("Snapshot replay requires the fixed study window")
        if not prefer_trusted or (not has_trusted_popnix and default_window):
            saved_bundle = self.load_saved_tables()
            if saved_bundle is not None:
                return saved_bundle
            if not prefer_trusted:
                raise FileNotFoundError(f"Missing curated snapshot tables in {self.out_dir}")

        hours_grid = self._generate_hourly_grid(start_ts_bkk, end_ts_bkk)
        dates = sorted({dt.strftime("%Y-%m-%d") for dt in hours_grid})

        wl_hourly = self.load_bkk021_waterlevel_hourly(dates)
        rain_hourly = self.load_popnix_rain_hourly(dates)
        roads_hourly, sensor_hour_map = self.load_popnix_roads_anusawari(dates)
        traffy_hourly, flood_reports_list, spatial_comparison = self.load_traffy_anusawari(
            dates, hours_grid[0], hours_grid[-1]
        )

        traffy_available_dates = set(spatial_comparison.get("traffy_available_dates", []))

        # 1. Build anusawari_hourly (1 row = 1 hour, dense grid including hours with no events)
        anusawari_hourly: List[Dict[str, Any]] = []
        for dt_obj in hours_grid:
            d_str = dt_obj.strftime("%Y-%m-%d")
            hr = dt_obj.hour
            key = (d_str, hr)

            rain = rain_hourly.get(key, {})
            wl = wl_hourly.get(key, {})
            rd = roads_hourly.get(key, {})
            tf = traffy_hourly.get(key, {})

            row = {
                "dt": d_str,
                "hour": hr,
                "ts_bkk": dt_obj.isoformat(),
                "timestamp_epoch": int(dt_obj.timestamp()),
                "khwaeng": STUDY_KHWAENG,
                "khet": STUDY_KHET,
                # Rain (POPNIX primary station 1, fallback to nearest usable)
                "rain_station_code": rain.get("rain_station_code"),
                "rain_station_name": rain.get("rain_station_name"),
                "rain_station_dist_km": rain.get("rain_station_dist_km"),
                "rain_is_fallback": rain.get("rain_is_fallback", False),
                "r1h_mm": rain.get("r1h_mm"),
                "r3h_mm": rain.get("r3h_mm"),
                "r24h_mm": rain.get("r24h_mm"),
                # Canal (ThaiWater BKK021 station 1)
                "water_station_id": PRIMARY_WATER_STATION_ID,
                "water_readings_count": wl.get("water_readings_count", 0),
                "avg_waterlevel_msl": wl.get("avg_waterlevel_msl"),
                "max_waterlevel_msl": wl.get("max_waterlevel_msl"),
                "min_bank_msl": wl.get("min_bank_msl", BKK021_MIN_BANK_MSL),
                "min_freeboard_m": wl.get("min_freeboard_m"),
                "is_overflow": wl.get("is_overflow", False),
                "risk_tier": wl.get("risk_tier", "NO_TELEMETRY"),
                # Road sensors (7 sensors in Anusawari; TN.BKA.01 active from Oct 29)
                "sensors_usable": rd.get("sensors_usable", 0),
                "road_sensors_usable": rd.get("road_sensors_usable", 0),
                "sensors_wet_count": rd.get("sensors_wet_count", 0),
                "sensors_wet_10cm_count": rd.get("sensors_wet_10cm_count", 0),
                "road_sensors_wet_count": rd.get("road_sensors_wet_count", 0),
                "road_sensors_wet_10cm_count": rd.get("road_sensors_wet_10cm_count", 0),
                "max_depth_cm": rd.get("max_depth_cm"),
                "max_depth_display": rd.get("max_depth_display"),
                "max_road_depth_cm": rd.get("max_road_depth_cm"),
                "max_road_depth_display": rd.get("max_road_depth_display"),
                "tunnel_depth_cm": rd.get("tunnel_depth_cm"),
                "tunnel_depth_display": rd.get("tunnel_depth_display"),
                "depth_censored": rd.get("depth_censored", False),
                "road_depth_censored": rd.get("road_depth_censored", False),
                "wet_sensor_codes": rd.get("wet_sensor_codes", ""),
                # Traffy Fondue counts in Khwaeng Anusawari (no text or PII)
                "traffy_available": d_str in traffy_available_dates,
                "total_reports": tf.get("total_reports", 0),
                "flood_reports": tf.get("flood_reports", 0),
                "non_flood_reports": tf.get("non_flood_reports", 0),
                "uncertain_reports": tf.get("uncertain_reports", 0),
            }
            anusawari_hourly.append(row)

        # 2. Build flood_events (gap > 3 hours = separate episode)
        flood_events = self._build_flood_events(anusawari_hourly)

        # 3. Build traffy_sensor_coverage (1 row = 1 flood complaint in Anusawari, no PII/text)
        traffy_sensor_coverage = self._build_traffy_sensor_coverage(
            flood_reports_list, anusawari_hourly, sensor_hour_map
        )

        return {
            "anusawari_hourly": anusawari_hourly,
            "input_source": "source_partitions",
            "flood_events": flood_events,
            "traffy_sensor_coverage": traffy_sensor_coverage,
            "spatial_comparison": spatial_comparison,
        }

    def _build_flood_events(self, hourly_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Cluster wet hours (sensors_wet_count > 0) into flood_events where gap > 3 hours starts a new event.
        Event 1 is marked start_censored=True because POPNIX started recording while water was already standing.
        """
        by_epoch = {r["timestamp_epoch"]: r for r in hourly_rows}
        clusters: List[List[Dict[str, Any]]] = []

        for r in hourly_rows:
            if r["sensors_wet_count"] <= 0:
                continue
            if not clusters:
                clusters.append([r])
                continue
            prev_last = clusters[-1][-1]
            gap_hours = (r["timestamp_epoch"] - prev_last["timestamp_epoch"]) // 3600
            if gap_hours > EVENT_GAP_HOURS_THRESHOLD:
                clusters.append([r])
            else:
                clusters[-1].append(r)

        events: List[Dict[str, Any]] = []
        for idx, wet_list in enumerate(clusters, start=1):
            first_wet = wet_list[0]
            last_wet = wet_list[-1]
            # Per Issue #24 note: Event 1 spans 2026-09-29 15:00 - 2026-10-02 18:00 with start_censored=True
            is_first_event = idx == 1 and first_wet["dt"] == "2026-09-29"
            start_epoch = (
                int(_parse_hour_bkk(DEFAULT_START_TS_BKK).timestamp())
                if is_first_event
                else first_wet["timestamp_epoch"]
            )
            end_epoch = last_wet["timestamp_epoch"]

            span_rows = [
                by_epoch[ep]
                for ep in range(start_epoch, end_epoch + 3600, 3600)
                if ep in by_epoch
            ]
            pre_3h_rows = [
                by_epoch[ep]
                for ep in range(start_epoch - 3 * 3600, start_epoch, 3600)
                if ep in by_epoch
            ]
            pre_6h_rows = [
                by_epoch[ep]
                for ep in range(start_epoch - 6 * 3600, start_epoch, 3600)
                if ep in by_epoch
            ]

            depths = [r["max_depth_cm"] for r in wet_list if r.get("max_depth_cm") is not None]
            road_depths = [r["max_road_depth_cm"] for r in wet_list if r.get("max_road_depth_cm") is not None]
            tunnel_depths = [r["tunnel_depth_cm"] for r in wet_list if r.get("tunnel_depth_cm") is not None]
            max_d = max(depths) if depths else None
            max_road_d = max(road_depths) if road_depths else None
            max_tunnel_d = max(tunnel_depths) if tunnel_depths else None

            pre_r1h_vals = [r["r1h_mm"] for r in pre_3h_rows if r.get("r1h_mm") is not None]
            pre_6h_vals = [r["r1h_mm"] for r in pre_6h_rows if r.get("r1h_mm") is not None]
            event_r1h_vals = [r["r1h_mm"] for r in span_rows if r.get("r1h_mm") is not None]
            event_r3h_vals = [r["r3h_mm"] for r in span_rows if r.get("r3h_mm") is not None]

            start_row = by_epoch.get(start_epoch, first_wet)
            start_r3h = start_row.get("r3h_mm")
            rain_before_start_mm = (
                start_r3h
                if start_r3h is not None
                else (round(sum(pre_r1h_vals), 1) if pre_r1h_vals else None)
            )

            fbs = [r["min_freeboard_m"] for r in span_rows if r.get("min_freeboard_m") is not None]
            start_fb = start_row.get("min_freeboard_m")
            if start_fb is None:
                start_fb = first_wet.get("min_freeboard_m")

            wet_codes_union = sorted({
                c
                for r in wet_list
                for c in (r.get("wet_sensor_codes") or "").split(",")
                if c
            })

            duration_hours = int((end_epoch - start_epoch) // 3600) + 1
            events.append({
                "event_id": idx,
                "start_ts_bkk": by_epoch.get(start_epoch, first_wet)["ts_bkk"],
                "first_wet_ts_bkk": first_wet["ts_bkk"],
                "end_ts_bkk": last_wet["ts_bkk"],
                "start_date_bkk": by_epoch.get(start_epoch, first_wet)["dt"],
                "end_date_bkk": last_wet["dt"],
                "duration_hours": duration_hours,
                "wet_hours_count": len(wet_list),
                "hours_at_or_above_10cm": sum(
                    1 for r in wet_list if (r.get("max_depth_cm") or 0) >= 10.0
                ),
                "hours_at_ceiling_20cm": sum(
                    1 for r in wet_list if (r.get("max_depth_cm") or 0) >= POPNIX_DEPTH_CEILING_CM
                ),
                "max_depth_cm": max_d,
                "max_depth_display": _format_depth_display(max_d),
                "max_road_depth_cm": max_road_d,
                "max_road_depth_display": _format_depth_display(max_road_d),
                "max_tunnel_depth_cm": max_tunnel_d,
                "depth_censored": bool(max_d is not None and max_d >= POPNIX_DEPTH_CEILING_CM),
                "rain_before_start_3h_mm": rain_before_start_mm,
                "rain_before_start_6h_mm": round(sum(pre_6h_vals), 1) if pre_6h_vals else None,
                "peak_r1h_mm": round(max(event_r1h_vals), 1) if event_r1h_vals else None,
                "peak_r3h_mm": round(max(event_r3h_vals), 1) if event_r3h_vals else None,
                "total_event_rain_mm": round(sum(event_r1h_vals), 1) if event_r1h_vals else None,
                "start_freeboard_m": start_fb,
                "min_freeboard_m": min(fbs) if fbs else None,
                "canal_overflow_during_event": any(r.get("is_overflow", False) for r in span_rows),
                "wet_sensors_count": len(wet_codes_union),
                "wet_sensor_codes": ",".join(wet_codes_union),
                "traffy_flood_reports": sum(r.get("flood_reports", 0) for r in span_rows),
                "traffy_total_reports": sum(r.get("total_reports", 0) for r in span_rows),
                "start_censored": bool(is_first_event),
            })

        return events

    def _build_traffy_sensor_coverage(
        self,
        flood_reports: List[Dict[str, Any]],
        hourly_rows: List[Dict[str, Any]],
        sensor_hour_map: Dict[Tuple[str, int, str], Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Build traffy_sensor_coverage table (1 row = 1 flood complaint in Khwaeng Anusawari).
        Strictly excludes complaint text, address strings, and personal identifiers.
        """
        hourly_by_epoch: Dict[int, Dict[str, Any]] = {
            r["timestamp_epoch"]: r for r in hourly_rows
        }
        anu_sensors_list = list(self.anusawari_sensors.values())

        rows: List[Dict[str, Any]] = []
        for rep in flood_reports:
            lat = rep["latitude"]
            lon = rep["longitude"]
            d_str = rep["report_date_bkk"]
            hr = rep["report_hour_bkk"]
            hr_dt = datetime.strptime(f"{d_str} {hr:02d}:00", "%Y-%m-%d %H:%M").replace(tzinfo=BKK)
            hr_epoch = int(hr_dt.timestamp())

            best_sensor = min(
                anu_sensors_list,
                key=lambda s: haversine_km(lat, lon, float(s["lat"]), float(s["lng"])),
            )
            dist_km = haversine_km(lat, lon, float(best_sensor["lat"]), float(best_sensor["lng"]))
            dist_m = round(dist_km * 1000.0, 1)
            nearest_code = best_sensor["code"]

            # Status of nearest sensor at exact report hour
            sh_exact = sensor_hour_map.get((d_str, hr, nearest_code))
            if not sh_exact or not sh_exact["has_usable_reading"]:
                nearest_status_exact = "no_data"
                nearest_depth_exact = None
            elif sh_exact["is_wet"]:
                nearest_status_exact = "wet"
                nearest_depth_exact = sh_exact["max_depth_cm"]
            else:
                nearest_status_exact = "dry"
                nearest_depth_exact = 0.0

            # Status of nearest sensor within +-1 hour
            pm1_Sensor_states = []
            for delta_h in (-1, 0, 1):
                ep = hr_epoch + delta_h * 3600
                dt_adj = datetime.fromtimestamp(ep, BKK)
                sh = sensor_hour_map.get((dt_adj.strftime("%Y-%m-%d"), dt_adj.hour, nearest_code))
                if sh and sh["has_usable_reading"]:
                    pm1_Sensor_states.append(sh)

            if not pm1_Sensor_states:
                nearest_status_pm1h = "no_data"
                nearest_max_depth_pm1h = None
            elif any(s["is_wet"] for s in pm1_Sensor_states):
                nearest_status_pm1h = "wet"
                nearest_max_depth_pm1h = max(s["max_depth_cm"] for s in pm1_Sensor_states)
            else:
                nearest_status_pm1h = "dry"
                nearest_max_depth_pm1h = 0.0

            # Status of ANY usable sensor in Khwaeng Anusawari at exact hour & within +-1 hour
            kh_exact = hourly_by_epoch.get(hr_epoch)
            if not kh_exact or kh_exact["sensors_usable"] == 0:
                khwaeng_status_exact = "no_data"
            elif kh_exact["sensors_wet_count"] > 0:
                khwaeng_status_exact = "wet"
            else:
                khwaeng_status_exact = "dry"

            kh_pm1_rows = [
                hourly_by_epoch[hr_epoch + dh * 3600]
                for dh in (-1, 0, 1)
                if (hr_epoch + dh * 3600) in hourly_by_epoch
            ]
            usable_pm1 = [r for r in kh_pm1_rows if r["sensors_usable"] > 0]
            if not usable_pm1:
                khwaeng_status_pm1h = "no_data"
                khwaeng_max_depth_pm1h = None
            elif any(r["sensors_wet_count"] > 0 for r in usable_pm1):
                khwaeng_status_pm1h = "wet"
                depths_pm1 = [r["max_depth_cm"] for r in usable_pm1 if r.get("max_depth_cm") is not None]
                khwaeng_max_depth_pm1h = max(depths_pm1) if depths_pm1 else None
            else:
                khwaeng_status_pm1h = "dry"
                khwaeng_max_depth_pm1h = 0.0

            rows.append(_public_coverage_row({
                "report_date_bkk": d_str,
                "report_hour_bkk": hr,
                "khwaeng": STUDY_KHWAENG,
                "khet": STUDY_KHET,
                "latitude": lat,
                "longitude": lon,
                "address_has_anusawari": rep["address_has_anusawari"],
                "nearest_sensor_code": nearest_code,
                "nearest_sensor_dist_m": dist_m,
                "is_beyond_500m": dist_km > 0.5,
                "nearest_sensor_status_at_report": nearest_status_exact,
                "nearest_sensor_depth_cm_at_report": nearest_depth_exact,
                "nearest_sensor_status_pm1h": nearest_status_pm1h,
                "nearest_sensor_max_depth_cm_pm1h": nearest_max_depth_pm1h,
                "khwaeng_sensor_status_at_report": khwaeng_status_exact,
                "khwaeng_sensor_status_pm1h": khwaeng_status_pm1h,
                "khwaeng_max_depth_cm_pm1h": khwaeng_max_depth_pm1h,
                "khwaeng_max_depth_display_pm1h": _format_depth_display(khwaeng_max_depth_pm1h),
            }))

        return rows

    def save_tables(self, built: Dict[str, Any]) -> Dict[str, Path]:
        """Save the curated tables as CSV and JSONL."""
        saved: Dict[str, Path] = {}
        out_dir = self.out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        for table_name in ("anusawari_hourly", "flood_events", "traffy_sensor_coverage"):
            rows = built[table_name]
            t_dir = self.out_dir / table_name
            t_dir.mkdir(parents=True, exist_ok=True)

            csv_path = t_dir / f"{table_name}.csv"
            jsonl_path = t_dir / f"{table_name}.jsonl"

            with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
                if rows:
                    writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                    writer.writeheader()
                    writer.writerows(rows)
            jsonl_path.write_text(
                "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows),
                encoding="utf-8",
            )
            saved[table_name] = csv_path

        with open(out_dir / "spatial_comparison.json", "w", encoding="utf-8") as f:
            json.dump(built.get("spatial_comparison", {}), f, ensure_ascii=False, indent=2)
        return saved

    def load_saved_tables(self) -> Optional[Dict[str, Any]]:
        """Replay the committed JSONL snapshot for the fixed study window."""
        paths = {
            name: self.out_dir / name / f"{name}.jsonl"
            for name in ("anusawari_hourly", "traffy_sensor_coverage")
        }
        if not all(path.is_file() for path in paths.values()):
            return None
        tables = {}
        for name, path in paths.items():
            with path.open(encoding="utf-8") as f:
                tables[name] = [json.loads(line) for line in f if line.strip()]
        start = _parse_hour_bkk(DEFAULT_START_TS_BKK)
        end = _parse_hour_bkk(DEFAULT_END_TS_BKK)
        hourly = [
            row for row in tables["anusawari_hourly"]
            if start <= _parse_hour_bkk(row["ts_bkk"]) <= end
        ]
        coverage = [
            _public_coverage_row(row) for row in tables["traffy_sensor_coverage"]
            if start <= _parse_hour_bkk(f"{row['report_date_bkk']} {row['report_hour_bkk']:02d}:00") <= end
        ]
        # Rebuild event spans from the retained hours, including events at the cutoff.
        spatial_comparison = {
            "pip_total_reports": sum(row["total_reports"] for row in hourly),
            "pip_flood_reports": len(coverage),
            "pip_flood_missing_address_khwaeng": sum(not row["address_has_anusawari"] for row in coverage),
        }
        return {
            "input_source": "snapshot",
            "anusawari_hourly": hourly,
            "flood_events": self._build_flood_events(hourly),
            "traffy_sensor_coverage": coverage,
            "spatial_comparison": spatial_comparison,
        }
