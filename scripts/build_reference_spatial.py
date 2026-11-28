"""
Reproducible Reference & Spatial Join Builder (Issue #3)
Owner: นายภูรินทร์ แก้วพ่วงเสก (PhurinKaewpuangsek)

Tasks implemented:
1. Downloads Bangkok khwaeng (adm3 subdistrict) boundaries from the Royal Thai Survey Department
   (RTSD) via OCHA Humanitarian Data Exchange (HDX COD-AB Thailand), converts geometries to WKT,
   and stores `reference/khwaeng_boundaries.csv`.
2. Selects wards within a configurable radius (default 1.0 km) of the 8 water-level stations
   in `reference/stations_water.json`, and evaluates point-in-polygon (`ST_Contains`) for the
   stations themselves.
3. Builds the ward <-> water-station and nearest usable rain-station (`reference/stations_rain.json`)
   mapping table at `reference/khwaeng_station_mapping.csv` (aligned with PR #13 / Issue #2's
   `sql/create_khwaeng_hourly.sql` schema as well as Issue #3's specification).
4. Evaluates spatial join (`ST_Contains`) coverage on the case-study Traffy coordinates and writes
   `evidence/reference_spatial/spatial_quality_report.json`.
"""

import argparse
import collections
import concurrent.futures
import csv
import hashlib
import json
import math
import re
import struct
import sys
import urllib.request
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.popnix_client import PopnixClient  # noqa: E402
from src.spatial import (  # noqa: E402
    KhwaengSpatialIndex,
    extract_address_khwaeng_khet,
    geojson_geometry_to_wkt,
    haversine_km,
    parse_wkt_polygons,
    point_in_single_polygon as _point_in_single_polygon,
    point_in_wkt,
    point_to_polygons_distance_km as _point_to_polygons_distance_km,
    point_to_wkt_distance_km,
)
from src.traffy_client import TraffyClient  # noqa: E402
from src.traffy_filter import classify_flood  # noqa: E402

BKK = timezone(timedelta(hours=7))

HDX_PACKAGE_API_URL = "https://data.humdata.org/api/3/action/package_show?id=cod-ab-tha"
HDX_DATASET_PAGE_URL = "https://data.humdata.org/dataset/cod-ab-tha"
HDX_GEOJSON_ZIP_URL = (
    "https://data.humdata.org/dataset/d24bdc45-eb4c-4e3d-8b16-44db02667c27/"
    "resource/89a09f13-7b83-458a-9531-4f2418613065/download/tha_admin_boundaries.geojson.zip"
)
HDX_LICENSE = "Creative Commons Attribution for Intergovernmental Organisations (CC BY-IGO)"
HDX_SOURCE_ORG = "Royal Thai Survey Department (RTSD) via OCHA Regional Office for Asia and the Pacific (HDX)"

DEFAULT_RADIUS_KM = 1.0

BOUNDARIES_TYPED_COLS: Dict[str, str] = {
    "center_lat": "DOUBLE",
    "center_lon": "DOUBLE",
    "area_sqkm": "DOUBLE",
}

MAPPING_TYPED_COLS: Dict[str, str] = {
    "center_lat": "DOUBLE",
    "center_lon": "DOUBLE",
    "within_radius_km": "BOOLEAN",
    "radius_threshold_km": "DOUBLE",
    "min_water_boundary_dist_km": "DOUBLE",
    "paired_water_station_id": "INT",
    "water_station_dist_km": "DOUBLE",
    "water_usable_for_freeboard": "BOOLEAN",
    "paired_rain_station_id": "INT",
    "rain_station_dist_km": "DOUBLE",
    "rain_boundary_dist_km": "DOUBLE",
    "rain_usable_for_rainfall": "BOOLEAN",
}

POPNIX_TYPED_COLS: Dict[str, str] = {
    "lat": "DOUBLE",
    "lng": "DOUBLE",
    "district_matches_source": "BOOLEAN",
    "boundary_dist_km": "DOUBLE",
}


def validate_csv_typed_columns(rows: List[Dict[str, Any]], typed_cols: Dict[str, str]) -> None:
    """Ensure OpenCSVSerde typed columns (DOUBLE/INT/BOOLEAN) are never empty or unparseable."""
    for idx, row in enumerate(rows):
        for col, col_type in typed_cols.items():
            val = row.get(col)
            ctype = col_type.upper()
            if val is None or val == "":
                raise ValueError(f"Row {idx} column {col!r} ({ctype}) must not be empty")
            if ctype == "DOUBLE":
                if isinstance(val, bool):
                    raise ValueError(f"Row {idx} column {col!r} (DOUBLE) got bool {val!r}")
                try:
                    fval = float(val)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Row {idx} column {col!r} (DOUBLE) invalid value {val!r}") from exc
                if not math.isfinite(fval):
                    raise ValueError(f"Row {idx} column {col!r} (DOUBLE) non-finite value {val!r}")
            elif ctype == "INT":
                if isinstance(val, bool) or not re.fullmatch(r"-?\d+", str(val).strip()):
                    raise ValueError(f"Row {idx} column {col!r} (INT) invalid value {val!r}")
            elif ctype == "BOOLEAN":
                if not isinstance(val, bool) and str(val) not in (
                    "true",
                    "false",
                    "True",
                    "False",
                    "TRUE",
                    "FALSE",
                ):
                    raise ValueError(f"Row {idx} column {col!r} (BOOLEAN) invalid value {val!r}")


def fetch_bangkok_wards_from_hdx(
    zip_url: str = HDX_GEOJSON_ZIP_URL, timeout: int = 30
) -> List[Dict[str, Any]]:
    """
    Download Bangkok (adm1_pcode == 'TH10') subdistrict (adm3 / khwaeng) features
    directly from the official HDX GeoJSON archive (`tha_admin_boundaries.geojson.zip`).
    Uses HTTP Range requests against the ZIP central directory and `tha_admin3.geojson`
    entry so it completes in seconds without writing a 436 MB archive to disk.
    """
    # 1. Read ZIP End of Central Directory (last 64 KB)
    tail_req = urllib.request.Request(
        zip_url,
        headers={"User-Agent": "CS341-TuamYang-ReferenceBuilder/1.0", "Range": "bytes=-65536"},
    )
    with urllib.request.urlopen(tail_req, timeout=timeout) as resp:
        tail = resp.read()

    eocd_pos = tail.rfind(b"PK\x05\x06")
    if eocd_pos == -1:
        raise RuntimeError("Could not locate ZIP End of Central Directory from HDX GeoJSON archive")

    _, _, _, _, total_entries, cd_size, _, _ = struct.unpack(
        "<4sHHHHIIH", tail[eocd_pos : eocd_pos + 22]
    )
    cd_start = eocd_pos - cd_size
    cd_data = tail[cd_start:eocd_pos]

    adm3_offset: Optional[int] = None
    adm3_comp_size: Optional[int] = None
    pos = 0
    for _ in range(total_entries):
        if pos + 46 > len(cd_data):
            break
        (
            _,
            _,
            _,
            _,
            _,
            _,
            _,
            _,
            comp_size,
            _,
            fname_len,
            extra_len,
            comment_len,
            _,
            _,
            _,
            local_offset,
        ) = struct.unpack("<4sHHHHHHIIIHHHHHII", cd_data[pos : pos + 46])
        fname = cd_data[pos + 46 : pos + 46 + fname_len].decode("utf-8", errors="replace")
        if fname == "tha_admin3.geojson":
            adm3_offset = local_offset
            adm3_comp_size = comp_size
            break
        pos += 46 + fname_len + extra_len + comment_len

    if adm3_offset is None or adm3_comp_size is None:
        raise RuntimeError("tha_admin3.geojson not found in HDX archive central directory")

    # 2. Stream compressed chunks of tha_admin3.geojson until all TH10 (Bangkok) features are read.
    # Bangkok (TH10) is ordered first in RTSD COD-AB (TH100101..TH105001, ~3 MB uncompressed, <1.5 MB compressed).
    chunk_len = min(2_000_000, adm3_comp_size + 512)
    range_end = adm3_offset + chunk_len
    entry_req = urllib.request.Request(
        zip_url,
        headers={
            "User-Agent": "CS341-TuamYang-ReferenceBuilder/1.0",
            "Range": f"bytes={adm3_offset}-{range_end}",
        },
    )
    with urllib.request.urlopen(entry_req, timeout=timeout) as resp:
        buf = resp.read()

    _, _, _, _, _, _, _, _, _, flen, elen = struct.unpack("<4sHHHHHIIIHH", buf[:30])
    data_start = 30 + flen + elen
    decompressor = zlib.decompressobj(-zlib.MAX_WBITS)
    text = decompressor.decompress(buf[data_start:]).decode("utf-8", errors="ignore")

    wards: List[Dict[str, Any]] = []
    for line in text.splitlines():
        line_s = line.strip().rstrip(",")
        if not line_s.startswith("{") or '"TH10"' not in line_s:
            continue
        feat = json.loads(line_s)
        props = feat.get("properties", {})
        if props.get("adm1_pcode") != "TH10":
            continue
        wkt = geojson_geometry_to_wkt(feat["geometry"])
        wards.append(
            {
                "khwaeng_code": str(props["adm3_pcode"]).strip(),
                "name_th": str(props["adm3_name1"]).strip(),
                "name_en": str(props["adm3_name"]).strip(),
                "khet": str(props["adm2_name1"]).strip(),
                "khet_code": str(props["adm2_pcode"]).strip(),
                "khet_en": str(props["adm2_name"]).strip(),
                "center_lat": round(float(props["center_lat"]), 6),
                "center_lon": round(float(props["center_lon"]), 6),
                "area_sqkm": round(float(props["area_sqkm"]), 6),
                "wkt": wkt,
            }
        )

    wards.sort(key=lambda w: w["khwaeng_code"])
    return wards


def select_wards_within_radius(
    wards: List[Dict[str, Any]],
    water_stations: List[Dict[str, Any]],
    radius_km: float = DEFAULT_RADIUS_KM,
) -> List[Dict[str, Any]]:
    """
    Return the subset of wards whose polygon boundary is within `radius_km`
    (default 1.0 km) of at least one water-level station.
    """
    selected: List[Dict[str, Any]] = []
    for w in wards:
        polygons = parse_wkt_polygons(w["wkt"])
        min_dist = min(
            _point_to_polygons_distance_km(
                float(st["latitude"]), float(st["longitude"]), polygons
            )
            for st in water_stations
        )
        if min_dist <= radius_km:
            selected.append(w)
    return selected


def build_ward_station_mapping(
    wards: List[Dict[str, Any]],
    water_stations: List[Dict[str, Any]],
    rain_stations: List[Dict[str, Any]],
    radius_km: float = DEFAULT_RADIUS_KM,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Build the ward <-> water-station and nearest usable rain-station mapping rows,
    along with a comprehensive data-quality summary dict.
    """
    usable_rain_stations = [
        s for s in rain_stations if s.get("usable_for_rainfall", True)
    ]
    if not usable_rain_stations:
        usable_rain_stations = list(rain_stations)

    # Pre-parse WKT polygons once per ward
    parsed_by_code: Dict[str, List[List[List[Tuple[float, float]]]]] = {
        w["khwaeng_code"]: parse_wkt_polygons(w["wkt"]) for w in wards
    }

    # Evaluate point-in-polygon and radius coverage per water station
    station_pip_results: List[Dict[str, Any]] = []
    station_wards_within_radius: Dict[int, List[str]] = {}
    for st in water_stations:
        st_id = int(st["api_station_id"])
        st_lat = float(st["latitude"])
        st_lon = float(st["longitude"])
        containing_wards: List[Dict[str, str]] = []
        wards_in_radius: List[Dict[str, Any]] = []

        for w in wards:
            polys = parsed_by_code[w["khwaeng_code"]]
            is_inside = any(_point_in_single_polygon(st_lon, st_lat, p) for p in polys)
            b_dist = 0.0 if is_inside else _point_to_polygons_distance_km(st_lat, st_lon, polys)
            if is_inside:
                containing_wards.append(
                    {
                        "khwaeng_code": w["khwaeng_code"],
                        "name_th": w["name_th"],
                        "khet": w["khet"],
                    }
                )
            if b_dist <= radius_km:
                wards_in_radius.append(
                    {
                        "khwaeng_code": w["khwaeng_code"],
                        "name_th": w["name_th"],
                        "khet": w["khet"],
                        "boundary_dist_km": round(b_dist, 4),
                    }
                )

        station_wards_within_radius[st_id] = [x["khwaeng_code"] for x in wards_in_radius]
        station_pip_results.append(
            {
                "api_station_id": st_id,
                "station_name_th": st["station_name_th"],
                "river_name_th": st.get("river_name_th", ""),
                "latitude": st_lat,
                "longitude": st_lon,
                "expected_tumbon_th": st.get("tumbon_th", ""),
                "expected_amphoe_th": st.get("amphoe_th", ""),
                "usable_for_freeboard": bool(st.get("usable_for_freeboard", True)),
                "quality_flag": st.get("quality_flag", "NORMAL"),
                "point_in_polygon_matched": len(containing_wards) > 0,
                "containing_wards": containing_wards,
                "wards_within_radius_count": len(wards_in_radius),
                "wards_within_radius": wards_in_radius,
            }
        )

    mapping_rows: List[Dict[str, Any]] = []
    for w in wards:
        code = w["khwaeng_code"]
        polys = parsed_by_code[code]
        c_lat = float(w["center_lat"])
        c_lon = float(w["center_lon"])

        # Distances from each water station to this ward's polygon boundary and centroid
        water_candidates = []
        within_st_ids: List[str] = []
        containing_st_ids: List[str] = []
        for st in water_stations:
            st_id = int(st["api_station_id"])
            st_lat = float(st["latitude"])
            st_lon = float(st["longitude"])
            is_inside = any(_point_in_single_polygon(st_lon, st_lat, p) for p in polys)
            b_dist = 0.0 if is_inside else _point_to_polygons_distance_km(st_lat, st_lon, polys)
            c_dist = haversine_km(c_lat, c_lon, st_lat, st_lon)
            if is_inside:
                containing_st_ids.append(str(st_id))
            if b_dist <= radius_km:
                within_st_ids.append(str(st_id))
            water_candidates.append((b_dist, c_dist, st))

        # Sort by polygon boundary distance first, breaking ties by centroid distance
        water_candidates.sort(key=lambda item: (round(item[0], 6), item[1]))
        min_b_dist, best_c_dist, best_water = water_candidates[0]

        # Nearest usable rain station (by ward centroid Haversine distance, matching CuratedBuilder)
        best_rain = min(
            usable_rain_stations,
            key=lambda rs: haversine_km(c_lat, c_lon, float(rs["latitude"]), float(rs["longitude"])),
        )
        rain_dist_km = haversine_km(
            c_lat, c_lon, float(best_rain["latitude"]), float(best_rain["longitude"])
        )
        rain_boundary_dist_km = _point_to_polygons_distance_km(
            float(best_rain["latitude"]), float(best_rain["longitude"]), polys
        )

        mapping_rows.append(
            {
                "khwaeng_code": code,
                "khwaeng": w["name_th"],
                "name_th": w["name_th"],
                "name_en": w["name_en"],
                "khet": w["khet"],
                "khet_code": w["khet_code"],
                "khet_en": w["khet_en"],
                "center_lat": w["center_lat"],
                "center_lon": w["center_lon"],
                "within_radius_km": len(within_st_ids) > 0,
                "radius_threshold_km": radius_km,
                "min_water_boundary_dist_km": round(min_b_dist, 4),
                "within_1km_water_station_ids": ";".join(within_st_ids),
                "containing_water_station_id": ";".join(containing_st_ids),
                "paired_water_station_id": int(best_water["api_station_id"]),
                "water_station_code": best_water.get("tele_station_oldcode", ""),
                "water_station_name": best_water.get("station_name_th", ""),
                "canal_name": best_water.get("river_name_th", ""),
                "water_station_dist_km": round(best_c_dist, 2),
                "water_quality_flag": best_water.get("quality_flag", "NORMAL"),
                "water_usable_for_freeboard": bool(best_water.get("usable_for_freeboard", True)),
                "paired_rain_station_id": int(best_rain["api_station_id"]),
                "rain_station_code": best_rain.get("tele_station_oldcode", ""),
                "rain_station_name": best_rain.get("station_name_th", ""),
                "rain_station_dist_km": round(rain_dist_km, 2),
                "rain_boundary_dist_km": round(rain_boundary_dist_km, 4),
                "rain_quality_flag": best_rain.get("quality_flag", "OK"),
                "rain_usable_for_rainfall": bool(best_rain.get("usable_for_rainfall", True)),
            }
        )

    selected_count = sum(1 for r in mapping_rows if r["within_radius_km"])
    zero_ward_stations = [
        s["api_station_id"]
        for s in station_pip_results
        if s["wards_within_radius_count"] == 0
    ]

    dq_summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_dataset": HDX_DATASET_PAGE_URL,
        "source_download_url": HDX_GEOJSON_ZIP_URL,
        "source_organization": HDX_SOURCE_ORG,
        "license": HDX_LICENSE,
        "radius_km": radius_km,
        "total_bangkok_wards_loaded": len(wards),
        "wards_selected_within_radius_count": selected_count,
        "stations_with_zero_wards_in_radius": zero_ward_stations,
        "water_stations_evaluated": len(water_stations),
        "water_stations_pip_inside_count": sum(
            1 for s in station_pip_results if s["point_in_polygon_matched"]
        ),
        "station_point_in_polygon_and_radius_checks": station_pip_results,
    }
    return mapping_rows, dq_summary


def evaluate_traffy_spatial_join_coverage(
    wards: List[Dict[str, Any]],
    curated_csv_path: Path,
) -> Dict[str, Any]:
    """
    Sanity-check ward-hour representative coordinates (`center_latitude`, `center_longitude`)
    in `data/curated/khwaeng_hourly/khwaeng_hourly.csv` weighted by `total_reports`.

    Note: Because `khwaeng_hourly.csv` stores aggregated ward-hour centroids rather than
    individual Traffy report coordinates, per-report PIP coverage for the checkpoint
    window is audited separately under `traffy_checkpoint_window_spatial_vs_address`.
    """
    if not curated_csv_path.is_file():
        return {"evaluated": False, "reason": f"{curated_csv_path} not found"}

    parsed_wards = [
        (w["khwaeng_code"], w["name_th"], w["khet"], parse_wkt_polygons(w["wkt"]))
        for w in wards
    ]

    with open(curated_csv_path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    total_reports = 0
    st_contains_matched_reports = 0
    address_regex_matched_reports = 0

    for r in rows:
        cnt = int(r.get("total_reports", 0))
        total_reports += cnt
        if r.get("khwaeng") and r.get("khwaeng") != "ไม่ระบุ":
            address_regex_matched_reports += cnt
        lat = float(r["center_latitude"])
        lon = float(r["center_longitude"])
        matched = False
        for _code, _nth, _khet, polys in parsed_wards:
            if any(_point_in_single_polygon(lon, lat, p) for p in polys):
                matched = True
                break
        if matched:
            st_contains_matched_reports += cnt

    return {
        "evaluated": True,
        "evaluation_granularity": "khwaeng_hourly_aggregated_center_coords",
        "granularity_note": (
            "Evaluates ward-hour representative center_latitude/center_longitude weighted by "
            "total_reports in khwaeng_hourly.csv; see traffy_checkpoint_window_spatial_vs_address "
            "for individual per-report PIP coverage."
        ),
        "total_reports": total_reports,
        "st_contains_matched_reports": st_contains_matched_reports,
        "st_contains_match_rate_pct": round(
            (st_contains_matched_reports / total_reports * 100.0) if total_reports else 0.0, 2
        ),
        "address_regex_matched_reports": address_regex_matched_reports,
        "address_regex_match_rate_pct": round(
            (address_regex_matched_reports / total_reports * 100.0) if total_reports else 0.0, 2
        ),
    }


def _normalize_district_name(raw_district: Any) -> str:
    text = re.sub(r"\s+", "", str(raw_district or ""))
    return re.sub(r"^เขต", "", text)


def build_popnix_sensor_khwaeng(
    spatial_index: KhwaengSpatialIndex,
    roads: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Map POPNIX road/tunnel sensors to Bangkok khwaeng/khet via point-in-polygon (Issue #23)."""
    rows: List[Dict[str, Any]] = []
    pip_matched = 0
    unmatched_codes: List[str] = []
    mismatches: List[Dict[str, Any]] = []
    all_ward_codes = [m["khwaeng_code"] for m in spatial_index.list_wards_metadata()]
    near_other_within_30m: List[Dict[str, Any]] = []
    anusawari_other_dists_m: List[float] = []

    for r in sorted(roads, key=lambda item: str(item.get("code") or "")):
        code = str(r["code"]).strip()
        sensor_type = "tunnel" if code.upper().startswith("TN.") else "road"
        lat = float(r["lat"])
        lng = float(r["lng"])
        src_district = _normalize_district_name(r.get("district"))

        hit = spatial_index.lookup_khwaeng(lat, lng)
        if hit is not None:
            pip_matched += 1
            ward = hit
            boundary_dist_km = 0.0
        else:
            unmatched_codes.append(code)
            nearest = spatial_index.nearest_khwaeng(lat, lng)
            if nearest is None:
                raise ValueError(f"POPNIX sensor {code} has invalid coordinates: ({lat}, {lng})")
            ward, boundary_dist_km = nearest

        other_dist_km, nearest_other_code = min(
            (spatial_index.distance_to_khwaeng_km(lat, lng, wc), wc)
            for wc in all_ward_codes
            if wc != ward["khwaeng_code"]
        )
        other_dist_m = round(other_dist_km * 1000.0, 1)
        if ward["khwaeng_code"] == "TH100502":
            anusawari_other_dists_m.append(other_dist_m)
        if other_dist_km < 0.03:
            near_other_within_30m.append(
                {
                    "sensor_code": code,
                    "khwaeng_code": ward["khwaeng_code"],
                    "nearest_other_khwaeng_code": nearest_other_code,
                    "nearest_other_dist_m": other_dist_m,
                }
            )

        district_matches = bool(src_district and src_district == ward["khet"])
        row = {
            "sensor_code": code,
            "sensor_type": sensor_type,
            "name": str(r.get("name") or "").strip(),
            "road": str(r.get("road") or "").strip(),
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "source_district": src_district,
            "khwaeng_code": ward["khwaeng_code"],
            "khwaeng": ward["khwaeng"],
            "khwaeng_en": ward["name_en"],
            "khet": ward["khet"],
            "khet_code": ward["khet_code"],
            "khet_en": ward["khet_en"],
            "district_matches_source": district_matches,
            "boundary_dist_km": round(boundary_dist_km, 6),
        }
        rows.append(row)
        if not district_matches:
            mismatches.append(
                {
                    "sensor_code": code,
                    "name": row["name"],
                    "lat": row["lat"],
                    "lng": row["lng"],
                    "source_district": src_district,
                    "pip_khwaeng_code": ward["khwaeng_code"],
                    "pip_khwaeng": ward["khwaeng"],
                    "pip_khet": ward["khet"],
                }
            )

    near_other_sorted = sorted(
        near_other_within_30m, key=lambda x: (x["nearest_other_dist_m"], x["sensor_code"])
    )
    anusawari_sensors = [r["sensor_code"] for r in rows if r["khwaeng_code"] == "TH100502"]
    summary = {
        "total_sensors": len(rows),
        "pip_matched_sensors": pip_matched,
        "unmatched_sensor_codes": unmatched_codes,
        "anusawari_sensor_count": len(anusawari_sensors),
        "anusawari_sensor_codes": anusawari_sensors,
        "anusawari_min_other_khwaeng_dist_m": min(anusawari_other_dists_m) if anusawari_other_dists_m else None,
        "district_mismatch_count": len(mismatches),
        "district_mismatches": mismatches,
        "sensors_within_30m_of_other_khwaeng_count": len(near_other_within_30m),
        "closest_other_khwaeng_sensors_m": near_other_sorted[:6],
    }
    return rows, summary


def summarize_traffy_spatial_vs_address(
    reports: Iterable[Dict[str, Any]],
    spatial_index: KhwaengSpatialIndex,
) -> Dict[str, Any]:
    """Compare coordinate PIP vs address-text khwaeng extraction across Traffy reports."""
    buckets = {
        "all_reports": {
            "total": 0,
            "missing_or_invalid_coords": 0,
            "outside_bangkok_coords": 0,
            "pip_matched": 0,
            "address_matched": 0,
            "address_missing_khwaeng": 0,
            "bkk_pip_rescued_missing_address_khwaeng": 0,
            "both_matched_same_khwaeng_name": 0,
            "both_matched_different_khwaeng_name": 0,
        },
        "flood_reports": {
            "total": 0,
            "missing_or_invalid_coords": 0,
            "outside_bangkok_coords": 0,
            "pip_matched": 0,
            "address_matched": 0,
            "address_missing_khwaeng": 0,
            "bkk_pip_rescued_missing_address_khwaeng": 0,
            "both_matched_same_khwaeng_name": 0,
            "both_matched_different_khwaeng_name": 0,
        },
    }
    anusawari: Dict[str, Any] = {
        "all_pip_count": 0,
        "all_address_count": 0,
        "flood_pip_count": 0,
        "flood_address_count": 0,
        "flood_both_anusawari": 0,
        "flood_pip_missing_address_khwaeng": 0,
        "flood_pip_neighbor_address_khwaeng": {},
        "flood_address_outside_pip_anusawari": 0,
    }
    anusawari_neighbor_counter: collections.Counter[str] = collections.Counter()
    non_rtsd_flood_counter: collections.Counter[str] = collections.Counter()

    for rec in reports:
        lat = rec.get("latitude")
        lon = rec.get("longitude")
        if "addr_khwaeng" in rec:
            addr_kh = rec.get("addr_khwaeng")
            res = spatial_index.assign_traffy_khwaeng(lat, lon, address=None, fallback_to_address=False)
            res["address_khwaeng"] = addr_kh
        else:
            res = spatial_index.assign_traffy_khwaeng(
                lat, lon, address=rec.get("address"), fallback_to_address=False
            )
            addr_kh = res["address_khwaeng"]

        is_flood = rec.get("flood_classification") == "flood"
        targets = ["all_reports", "flood_reports"] if is_flood else ["all_reports"]

        for key in targets:
            b = buckets[key]
            b["total"] += 1
            if not res["has_valid_coordinates"]:
                b["missing_or_invalid_coords"] += 1
            elif res["match_method"] == "PIP":
                b["pip_matched"] += 1
            else:
                b["outside_bangkok_coords"] += 1

            if addr_kh:
                b["address_matched"] += 1
            else:
                b["address_missing_khwaeng"] += 1

            if res["match_method"] == "PIP" and not addr_kh:
                b["bkk_pip_rescued_missing_address_khwaeng"] += 1
            elif res["match_method"] == "PIP" and addr_kh:
                if res["khwaeng"] == addr_kh:
                    b["both_matched_same_khwaeng_name"] += 1
                else:
                    b["both_matched_different_khwaeng_name"] += 1

        if is_flood and addr_kh and not spatial_index.is_known_khwaeng_name(addr_kh):
            non_rtsd_flood_counter[str(addr_kh)] += 1

        in_pip_anusawari = res.get("khwaeng_code") == "TH100502"
        in_addr_anusawari = addr_kh == "อนุสาวรีย์"
        if in_pip_anusawari:
            anusawari["all_pip_count"] += 1
            if is_flood:
                anusawari["flood_pip_count"] += 1
                if in_addr_anusawari:
                    anusawari["flood_both_anusawari"] += 1
                elif not addr_kh:
                    anusawari["flood_pip_missing_address_khwaeng"] += 1
                else:
                    anusawari_neighbor_counter[str(addr_kh)] += 1
        if in_addr_anusawari:
            anusawari["all_address_count"] += 1
            if is_flood:
                anusawari["flood_address_count"] += 1
                if not in_pip_anusawari:
                    anusawari["flood_address_outside_pip_anusawari"] += 1

    anusawari["flood_pip_neighbor_address_khwaeng"] = {
        k: c for k, c in sorted(anusawari_neighbor_counter.items(), key=lambda kv: (-kv[1], kv[0]))
    }

    for key in ("all_reports", "flood_reports"):
        b = buckets[key]
        tot = b["total"]
        bkk_tot = b["pip_matched"]
        b["pip_match_rate_pct_of_total"] = round((b["pip_matched"] / tot * 100.0) if tot else 0.0, 2)
        b["outside_bangkok_rate_pct_of_total"] = round(
            (b["outside_bangkok_coords"] / tot * 100.0) if tot else 0.0, 2
        )
        b["address_match_rate_pct_of_total"] = round((b["address_matched"] / tot * 100.0) if tot else 0.0, 2)
        b["address_missing_rate_pct_of_total"] = round((b["address_missing_khwaeng"] / tot * 100.0) if tot else 0.0, 2)
        b["bkk_pip_rescued_pct_of_bkk_pip"] = round(
            (b["bkk_pip_rescued_missing_address_khwaeng"] / bkk_tot * 100.0) if bkk_tot else 0.0, 2
        )

    flood_tot = buckets["flood_reports"]["total"]
    flood_missing_addr = buckets["flood_reports"]["address_missing_khwaeng"]
    non_rtsd_total = sum(non_rtsd_flood_counter.values())
    total_unjoinable = flood_missing_addr + non_rtsd_total
    top_non_rtsd = {
        k: c
        for k, c in sorted(non_rtsd_flood_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    }

    return {
        "all_reports": buckets["all_reports"],
        "flood_reports": buckets["flood_reports"],
        "anusawari_th100502": anusawari,
        "flood_reports_name_join_gaps_vs_rtsd_169": {
            "missing_address_khwaeng": flood_missing_addr,
            "non_rtsd_or_misspelled_khwaeng_names": non_rtsd_total,
            "total_unjoinable_by_name_to_rtsd_169": total_unjoinable,
            "unjoinable_pct_of_flood_reports": round(
                (total_unjoinable / flood_tot * 100.0) if flood_tot else 0.0, 2
            ),
            "top_non_rtsd_or_misspelled_names": top_non_rtsd,
        },
    }


def build_discrepancy_notes(
    spatial_index: KhwaengSpatialIndex,
    water_stations: List[Dict[str, Any]],
    rain_stations: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Programmatically compute and verify reference discrepancy notes for Issue #23."""
    bkk021 = next(
        (s for s in water_stations if int(s.get("api_station_id", -1)) == 1),
        water_stations[0],
    )
    bkk021_lat = float(bkk021["latitude"])
    bkk021_lon = float(bkk021["longitude"])
    bkk021_hit = spatial_index.lookup_khwaeng(bkk021_lat, bkk021_lon)
    if bkk021_hit is None:
        raise RuntimeError("BKK021 coordinate did not match any Bangkok khwaeng polygon")
    dist_to_anusawari = round(
        spatial_index.distance_to_khwaeng_km(bkk021_lat, bkk021_lon, "TH100502"), 4
    )

    wards_meta = spatial_index.list_wards_metadata()
    rtsd_per_khet = collections.Counter(m["khet"] for m in wards_meta)
    bma_2017_split_spec = [
        ("ดินแดง", 2),
        ("บางนา", 2),
        ("บางบอน", 4),
        ("พญาไท", 2),
        ("พระโขนง", 2),
        ("สวนหลวง", 3),
        ("สะพานสูง", 3),
    ]
    split_rows: List[Dict[str, Any]] = []
    for khet_name, bma_cnt in bma_2017_split_spec:
        rtsd_cnt = int(rtsd_per_khet.get(khet_name, 0))
        split_rows.append(
            {
                "khet": khet_name,
                "rtsd_count": rtsd_cnt,
                "bma_count": bma_cnt,
                "delta": bma_cnt - rtsd_cnt,
            }
        )
    delta_total = sum(r["delta"] for r in split_rows)
    rtsd_total = spatial_index.ward_count
    bang_khen_wards = sorted(
        (m for m in wards_meta if m["khet"] == "บางเขน"),
        key=lambda m: m["khwaeng_code"],
    )

    return {
        "bkk021_and_popnix_rain_station_1": {
            "thaiwater_api_station_id": int(bkk021["api_station_id"]),
            "thaiwater_station_code": str(bkk021.get("tele_station_oldcode", "BKK021")),
            "popnix_rain_station_code": "1",
            "station_name_th": str(bkk021.get("station_name_th", "")),
            "latitude": bkk021_lat,
            "longitude": bkk021_lon,
            "metadata_tumbon_th": str(bkk021.get("tumbon_th", "")),
            "metadata_amphoe_th": str(bkk021.get("amphoe_th", "")),
            "pip_khwaeng_code": bkk021_hit["khwaeng_code"],
            "pip_khwaeng": bkk021_hit["khwaeng"],
            "pip_khet": bkk021_hit["khet"],
            "distance_to_anusawari_th100502_km": dist_to_anusawari,
            "resolution": (
                "Adopt coordinate-based PIP truth (TH103002 Sena Nikhom, 12.6 m across "
                "Khlong Bang Bua boundary canal from TH100502 Anusawari) while pairing "
                "BKK021 / POPNIX Station 1 as Anusawari's boundary canal & rain gauge."
            ),
        },
        "rtsd_169_vs_bma_180_khwaengs": {
            "rtsd_hdx_khwaeng_count": rtsd_total,
            "bma_current_khwaeng_count": rtsd_total + delta_total,
            "delta_khwaeng_count": delta_total,
            "cause": (
                "BMA subdistrict reorganization announced 2017-07-26 (Royal Gazette Vol. 134 "
                "Special Part 215 Ngor, 2017-08-31) split 7 single-khwaeng districts into "
                "18 khwaengs (+11 net). RTSD COD-AB retains pre-split polygons for those 7 districts."
            ),
            "districts_with_2017_splits": split_rows,
            "bang_khen_study_area_affected": False,
            "bang_khen_khwaengs": [
                f"{m['khwaeng']} ({m['khwaeng_code']})" for m in bang_khen_wards
            ],
        },
    }


def update_quality_report(report_path: Path, updates: Dict[str, Any]) -> Dict[str, Any]:
    """Merge `updates` into `report_path` JSON without dropping existing sections."""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    existing: Dict[str, Any] = {}
    if report_path.is_file():
        existing = json.loads(report_path.read_text(encoding="utf-8"))
    merged = {**existing, **updates}
    report_path.write_text(
        json.dumps(merged, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return merged


def _fetch_or_load_traffy_utc_day(utc_day: date, cache_dir: Path) -> Tuple[date, List[List[Any]]]:
    cache_file = cache_dir / f"utc={utc_day.isoformat()}.json"
    if cache_file.is_file():
        return utc_day, json.loads(cache_file.read_text(encoding="utf-8"))

    client = TraffyClient()
    day_rows: List[List[Any]] = []
    for page in client.iter_pages(utc_day, utc_day, allow_total_change=True):
        for raw in page["response"].get("results") or []:
            tid = str(raw.get("ticket_id") or "").strip()
            if not tid:
                continue
            try:
                ts = datetime.fromisoformat(str(raw["timestamp"]).strip().replace("Z", "+00:00"))
            except (KeyError, ValueError):
                continue
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            local_dt = ts.astimezone(BKK)

            lat = lon = None
            coords = raw.get("coords")
            if isinstance(coords, (list, tuple)) and len(coords) == 2:
                try:
                    lon_f, lat_f = float(coords[0]), float(coords[1])
                    if math.isfinite(lat_f) and math.isfinite(lon_f):
                        lat, lon = round(lat_f, 6), round(lon_f, 6)
                except (TypeError, ValueError):
                    lat = lon = None

            cats: List[str] = []
            for k in ("type", "problem_type_abdul"):
                v = raw.get(k) or []
                cats.extend([v] if isinstance(v, str) else [str(x) for x in v if x])
            decision = classify_flood(raw.get("description"), cats)["flood_classification"]

            sub_field = str(raw.get("subdistrict") or "").strip()
            sub_field = re.sub(r"^แขวง\s*", "", sub_field) or None
            addr_kh, _addr_khet = extract_address_khwaeng_khet(raw.get("address"))
            resolved_addr_kh = sub_field or addr_kh

            tid_hash = hashlib.sha256(tid.encode("utf-8")).hexdigest()[:16]
            day_rows.append(
                [tid_hash, local_dt.date().isoformat(), decision, lat, lon, resolved_addr_kh]
            )
    tmp_file = cache_dir / f".tmp_utc={utc_day.isoformat()}.json"
    tmp_file.write_text(json.dumps(day_rows, ensure_ascii=False), encoding="utf-8")
    tmp_file.replace(cache_file)
    print(f"  cached traffy spatial audit utc={utc_day.isoformat()} ({len(day_rows)} rows)", file=sys.stderr, flush=True)
    return utc_day, day_rows


def audit_traffy_window_spatial_vs_address(
    spatial_index: KhwaengSpatialIndex,
    start_bkk: str,
    end_bkk: str,
    cache_dir: Path,
    workers: int = 5,
) -> Dict[str, Any]:
    """Fetch/cache anonymized Traffy spatial attributes for [start_bkk..end_bkk] and summarize."""
    first = date.fromisoformat(start_bkk)
    last = date.fromisoformat(end_bkk)
    cache_dir.mkdir(parents=True, exist_ok=True)

    utc_days: List[date] = []
    cur = first - timedelta(days=1)
    while cur <= last:
        utc_days.append(cur)
        cur += timedelta(days=1)

    results_by_day: Dict[date, List[List[Any]]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_fetch_or_load_traffy_utc_day, d, cache_dir): d for d in utc_days}
        for fut in concurrent.futures.as_completed(futures):
            d_done, rows = fut.result()
            results_by_day[d_done] = rows

    # Deduplicate in chronological UTC order so later updates win deterministically
    dedup_by_id: Dict[str, Dict[str, Any]] = {}
    for utc_day in utc_days:
        for tid_hash, d_str, decision, lat, lon, addr_kh in results_by_day[utc_day]:
            d_obj = date.fromisoformat(d_str)
            if not (first <= d_obj <= last):
                continue
            dedup_by_id[tid_hash] = {
                "latitude": lat,
                "longitude": lon,
                "addr_khwaeng": addr_kh,
                "flood_classification": decision,
            }

    summary = summarize_traffy_spatial_vs_address(dedup_by_id.values(), spatial_index)
    return {
        "window_bkk_inclusive": [start_bkk, end_bkk],
        "days_evaluated": (last - first).days + 1,
        **summary,
    }


def _default_audit_report_key(start_bkk: str, end_bkk: str) -> str:
    if (start_bkk, end_bkk) == ("2026-09-29", "2026-11-27"):
        return "traffy_final_window_spatial_vs_address"
    if (start_bkk, end_bkk) == ("2026-09-24", "2026-09-26"):
        return "traffy_checkpoint_window_spatial_vs_address"
    return f"traffy_window_spatial_vs_address_{start_bkk}_{end_bkk}"


def save_csv(
    path: Path,
    rows: List[Dict[str, Any]],
    typed_cols: Optional[Dict[str, str]] = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    if typed_cols:
        validate_csv_typed_columns(rows, typed_cols)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build Bangkok ward WKT boundaries, station mapping, and POPNIX sensor khwaeng mapping (Issues #3 & #23)."
    )
    parser.add_argument(
        "--radius-km",
        type=float,
        default=DEFAULT_RADIUS_KM,
        help="Radius in km around the 8 water stations to select nearby wards (default: 1.0)",
    )
    parser.add_argument(
        "--reference-dir",
        type=Path,
        default=PROJECT_ROOT / "reference",
        help="Path to reference/ directory",
    )
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=PROJECT_ROOT / "evidence" / "reference_spatial",
        help="Path to write data quality & spatial join evidence JSON",
    )
    parser.add_argument(
        "--popnix-only",
        action="store_true",
        help="Use existing reference/khwaeng_boundaries.csv and rebuild only reference/popnix_sensor_khwaeng.csv",
    )
    parser.add_argument(
        "--audit-traffy-window",
        nargs=2,
        metavar=("START_BKK", "END_BKK"),
        help="Evaluate Traffy PIP vs address match rates over [START_BKK, END_BKK] (cached in work/spatial_audit)",
    )
    parser.add_argument(
        "--report-key",
        type=str,
        default=None,
        help="Optional JSON key in spatial_quality_report.json for --audit-traffy-window",
    )
    args = parser.parse_args()

    ref_dir: Path = args.reference_dir
    boundaries_csv = ref_dir / "khwaeng_boundaries.csv"
    evidence_dir: Path = args.evidence_dir
    evidence_dir.mkdir(parents=True, exist_ok=True)
    report_path = evidence_dir / "spatial_quality_report.json"

    if args.audit_traffy_window:
        start_bkk, end_bkk = args.audit_traffy_window
        spatial_index = KhwaengSpatialIndex.from_csv(boundaries_csv)
        audit_res = audit_traffy_window_spatial_vs_address(
            spatial_index=spatial_index,
            start_bkk=start_bkk,
            end_bkk=end_bkk,
            cache_dir=PROJECT_ROOT / "work" / "spatial_audit",
        )
        target_key = args.report_key or _default_audit_report_key(start_bkk, end_bkk)
        update_quality_report(report_path, {target_key: audit_res})
        print(json.dumps({target_key: audit_res}, ensure_ascii=False, indent=2))
        return 0

    if args.popnix_only:
        if not boundaries_csv.is_file():
            raise FileNotFoundError(f"Missing {boundaries_csv}; run without --popnix-only first")
        spatial_index = KhwaengSpatialIndex.from_csv(boundaries_csv)
        print("Fetching POPNIX road sensors metadata from https://flood.pop.in.th/api_roads.php ...")
        roads = PopnixClient().fetch_roads_snapshot().data["roads"]
        popnix_rows, popnix_summary = build_popnix_sensor_khwaeng(spatial_index, roads)
        popnix_csv = ref_dir / "popnix_sensor_khwaeng.csv"
        save_csv(popnix_csv, popnix_rows, typed_cols=POPNIX_TYPED_COLS)
        print(f"Saved POPNIX sensor <-> khwaeng mapping ({len(popnix_rows)} sensors) to: {popnix_csv}")
        updates: Dict[str, Any] = {"popnix_sensor_spatial_join": popnix_summary}
        water_path = ref_dir / "stations_water.json"
        rain_path = ref_dir / "stations_rain.json"
        if water_path.is_file():
            water_st = json.loads(water_path.read_text(encoding="utf-8"))
            rain_st = json.loads(rain_path.read_text(encoding="utf-8")) if rain_path.is_file() else None
            updates["discrepancy_notes"] = build_discrepancy_notes(spatial_index, water_st, rain_st)
        update_quality_report(report_path, updates)
        print(
            f"POPNIX Summary: total={popnix_summary['total_sensors']}, "
            f"pip_matched={popnix_summary['pip_matched_sensors']}, "
            f"anusawari={popnix_summary['anusawari_sensor_count']}, "
            f"district_mismatches={popnix_summary['district_mismatch_count']}"
        )
        return 0

    water_stations = json.loads((ref_dir / "stations_water.json").read_text(encoding="utf-8"))
    rain_stations = json.loads((ref_dir / "stations_rain.json").read_text(encoding="utf-8"))

    print(f"Downloading Bangkok adm3 (khwaeng) boundaries from HDX ({HDX_GEOJSON_ZIP_URL})...")
    wards = fetch_bangkok_wards_from_hdx()
    print(f"Loaded {len(wards)} Bangkok wards from Royal Thai Survey Department (HDX COD-AB).")

    save_csv(boundaries_csv, wards, typed_cols=BOUNDARIES_TYPED_COLS)
    print(f"Saved WKT boundaries to: {boundaries_csv}")

    mapping_rows, dq_summary = build_ward_station_mapping(
        wards=wards,
        water_stations=water_stations,
        rain_stations=rain_stations,
        radius_km=args.radius_km,
    )
    mapping_csv = ref_dir / "khwaeng_station_mapping.csv"
    save_csv(mapping_csv, mapping_rows, typed_cols=MAPPING_TYPED_COLS)
    print(f"Saved ward <-> station mapping to: {mapping_csv}")

    spatial_index = KhwaengSpatialIndex(wards)
    print("Fetching POPNIX road sensors metadata from https://flood.pop.in.th/api_roads.php ...")
    roads = PopnixClient().fetch_roads_snapshot().data["roads"]
    popnix_rows, popnix_summary = build_popnix_sensor_khwaeng(spatial_index, roads)
    popnix_csv = ref_dir / "popnix_sensor_khwaeng.csv"
    save_csv(popnix_csv, popnix_rows, typed_cols=POPNIX_TYPED_COLS)
    print(f"Saved POPNIX sensor <-> khwaeng mapping ({len(popnix_rows)} sensors) to: {popnix_csv}")

    curated_csv = PROJECT_ROOT / "data" / "curated" / "khwaeng_hourly" / "khwaeng_hourly.csv"
    dq_summary["traffy_spatial_join_evaluation"] = evaluate_traffy_spatial_join_coverage(
        wards, curated_csv
    )
    dq_summary["popnix_sensor_spatial_join"] = popnix_summary
    dq_summary["discrepancy_notes"] = build_discrepancy_notes(
        spatial_index, water_stations, rain_stations
    )

    update_quality_report(report_path, dq_summary)
    print(f"Saved data quality report to: {report_path}")

    print(
        f"Summary: wards_loaded={dq_summary['total_bangkok_wards_loaded']}, "
        f"selected_within_{args.radius_km}km={dq_summary['wards_selected_within_radius_count']}, "
        f"zero_ward_stations={dq_summary['stations_with_zero_wards_in_radius']}, "
        f"stations_pip_inside={dq_summary['water_stations_pip_inside_count']}/{dq_summary['water_stations_evaluated']}, "
        f"popnix_pip={popnix_summary['pip_matched_sensors']}/{popnix_summary['total_sensors']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
