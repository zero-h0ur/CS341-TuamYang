"""
Unit and integration tests for Issues #3 & #23:
[Reference + Spatial join] Bangkok khwaeng boundaries, station/POPNIX sensor matching, and Traffy PIP
Owner: PhurinKaewpuangsek

Covers:
1. Seam A & B: Distance and radius logic, WKT POLYGON/MULTIPOLYGON/hole parsing, half-open ray-casting edge cases.
2. Seam C & D: Ward <-> water/rain station mapping contracts, CSV <-> Athena DDL positional column alignment, and typed-cell checks.
3. Issue #23 Seam 1: Public lookup, nearest-khwaeng validation, & Traffy PIP/fallback behavior of `src.spatial.KhwaengSpatialIndex`.
4. Issue #23 Seam 2: POPNIX 248 sensor -> khwaeng/khet PIP mapping & reproducible Traffy spatial-vs-address evidence builder.
"""

import csv
import json
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REFERENCE_DIR = PROJECT_ROOT / "reference"
SQL_DIR = PROJECT_ROOT / "sql"


class TestReferenceSpatialGeometryAndWkt(unittest.TestCase):
    """Seam A & B: WKT conversion, parseability, point-in-polygon, and distance/radius logic."""

    def test_geojson_to_wkt_and_parse_wkt_roundtrip(self):
        from scripts.build_reference_spatial import geojson_geometry_to_wkt, parse_wkt_polygons

        poly_geom = {
            "type": "Polygon",
            "coordinates": [
                [
                    [100.50, 13.70],
                    [100.60, 13.70],
                    [100.60, 13.80],
                    [100.50, 13.80],
                    [100.50, 13.70],
                ]
            ],
        }
        wkt = geojson_geometry_to_wkt(poly_geom)
        self.assertTrue(wkt.startswith("POLYGON (("))
        parsed = parse_wkt_polygons(wkt)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(len(parsed[0][0]), 5)
        self.assertAlmostEqual(parsed[0][0][0][0], 100.50)
        self.assertAlmostEqual(parsed[0][0][0][1], 13.70)

    def test_point_in_polygon_and_boundary_distance_km(self):
        from scripts.build_reference_spatial import (
            point_in_wkt,
            point_to_wkt_distance_km,
        )

        # Box from lon 100.50..100.60, lat 13.70..13.80
        wkt = "POLYGON ((100.5 13.7, 100.6 13.7, 100.6 13.8, 100.5 13.8, 100.5 13.7))"

        # Inside point
        self.assertTrue(point_in_wkt(13.75, 100.55, wkt))
        self.assertEqual(point_to_wkt_distance_km(13.75, 100.55, wkt), 0.0)

        # Outside point ~1.11 km north of lat 13.80 (0.01 deg lat ~ 1.11195 km)
        self.assertFalse(point_in_wkt(13.81, 100.55, wkt))
        dist_north = point_to_wkt_distance_km(13.81, 100.55, wkt)
        self.assertAlmostEqual(dist_north, 1.112, delta=0.05)

    def test_filter_wards_within_radius_parameterizable(self):
        from scripts.build_reference_spatial import select_wards_within_radius

        wards = [
            {
                "khwaeng_code": "TH100101",
                "name_th": "พระบรมมหาราชวัง",
                "name_en": "Phraborom Maharatchawang",
                "khet": "พระนคร",
                "khet_code": "TH1001",
                "khet_en": "Phra Nakhon",
                "center_lat": 13.75,
                "center_lon": 100.55,
                "area_sqkm": 1.5,
                "wkt": "POLYGON ((100.5 13.7, 100.6 13.7, 100.6 13.8, 100.5 13.8, 100.5 13.7))",
            },
            {
                "khwaeng_code": "TH100102",
                "name_th": "วังบูรพาภิรมย์",
                "name_en": "Wang Burapha Phirom",
                "khet": "พระนคร",
                "khet_code": "TH1001",
                "khet_en": "Phra Nakhon",
                "center_lat": 13.85,
                "center_lon": 100.55,
                "area_sqkm": 1.2,
                "wkt": "POLYGON ((100.5 13.805, 100.6 13.805, 100.6 13.82, 100.5 13.82, 100.5 13.805))",
            },
        ]
        stations = [
            {
                "api_station_id": 999,
                "station_name_th": "สถานีทดสอบ",
                "river_name_th": "คลองทดสอบ",
                "latitude": 13.75,
                "longitude": 100.55,
                "usable_for_freeboard": True,
                "quality_flag": "NORMAL",
            }
        ]

        # At 1.0 km radius, only TH100101 (containing the station, dist=0.0) is within radius;
        # TH100102 starts at lat 13.805 (~0.55 km from 13.80 boundary, ~6.1 km from 13.75 station)
        sel_tight = select_wards_within_radius(wards, stations, radius_km=1.0)
        self.assertEqual([w["khwaeng_code"] for w in sel_tight], ["TH100101"])

        # At 10.0 km radius, both wards are within radius of the station at 13.75
        sel_wide = select_wards_within_radius(wards, stations, radius_km=10.0)
        self.assertEqual([w["khwaeng_code"] for w in sel_wide], ["TH100101", "TH100102"])

    def test_multipolygon_holes_half_open_edges_and_near_horizontal_raycast(self):
        from src.spatial import parse_wkt_polygons, point_in_wkt

        # 1. MULTIPOLYGON with two disjoint parts
        mp_wkt = (
            "MULTIPOLYGON ("
            "((100.50 13.70, 100.52 13.70, 100.52 13.72, 100.50 13.72, 100.50 13.70)), "
            "((100.60 13.80, 100.62 13.80, 100.62 13.82, 100.60 13.82, 100.60 13.80))"
            ")"
        )
        mp_parsed = parse_wkt_polygons(mp_wkt)
        self.assertEqual(len(mp_parsed), 2)
        self.assertTrue(point_in_wkt(13.71, 100.51, mp_wkt))
        self.assertTrue(point_in_wkt(13.81, 100.61, mp_wkt))
        self.assertFalse(point_in_wkt(13.75, 100.55, mp_wkt))

        # 2. POLYGON with interior hole + half-open boundary semantics
        hole_wkt = (
            "POLYGON ("
            "(0 0, 10 0, 10 10, 0 10, 0 0), "
            "(4 4, 6 4, 6 6, 4 6, 4 4)"
            ")"
        )
        self.assertTrue(point_in_wkt(2.0, 2.0, hole_wkt))   # inside outer ring, outside hole
        self.assertFalse(point_in_wkt(5.0, 5.0, hole_wkt))  # inside hole -> excluded
        self.assertFalse(point_in_wkt(4.0, 4.0, hole_wkt))  # hole vertex -> excluded
        # Half-open exterior square edges: bottom & left inside, top & right outside, exterior vertex inside
        self.assertTrue(point_in_wkt(0.0, 0.0, hole_wkt))   # lat=0, lon=0 exterior vertex
        self.assertTrue(point_in_wkt(0.0, 5.0, hole_wkt))   # bottom edge (lat=0, lon=5)
        self.assertFalse(point_in_wkt(10.0, 5.0, hole_wkt)) # top edge (lat=10, lon=5)
        self.assertTrue(point_in_wkt(5.0, 0.0, hole_wkt))   # left edge (lat=5, lon=0)
        self.assertFalse(point_in_wkt(5.0, 10.0, hole_wkt)) # right edge (lat=5, lon=10)

        # 3. Regression (m2): near-horizontal edge with (yj - yi) == -1e-15 must not raise ZeroDivisionError
        near_horiz_wkt = "POLYGON ((1 0, 0 1e-15, 0 1, 1 1, 1 0))"
        self.assertTrue(point_in_wkt(5e-16, 0.5, near_horiz_wkt))


class TestReferenceSpatialOutputsAndContracts(unittest.TestCase):
    """Seam C & D: Generated reference CSVs, station mapping invariants, PR #13 column compatibility, and Athena SQL."""

    def setUp(self):
        self.boundaries_csv = REFERENCE_DIR / "khwaeng_boundaries.csv"
        self.mapping_csv = REFERENCE_DIR / "khwaeng_station_mapping.csv"
        self.water_json = REFERENCE_DIR / "stations_water.json"
        self.rain_json = REFERENCE_DIR / "stations_rain.json"
        self.sql_file = SQL_DIR / "spatial_join_traffy.sql"

    def test_khwaeng_boundaries_csv_exists_and_all_wkts_are_parseable(self):
        from scripts.build_reference_spatial import parse_wkt_polygons

        self.assertTrue(self.boundaries_csv.is_file(), "reference/khwaeng_boundaries.csv must exist")
        with open(self.boundaries_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))

        # Royal Thai Survey Department (HDX COD-AB) has 169 adm3 wards in Bangkok (TH10)
        self.assertEqual(len(rows), 169)

        required_cols = {"khwaeng_code", "name_th", "name_en", "khet", "wkt"}
        self.assertTrue(required_cols.issubset(set(rows[0].keys())))

        for r in rows:
            self.assertTrue(r["khwaeng_code"].startswith("TH10"))
            self.assertTrue(len(r["name_th"].strip()) > 0)
            self.assertTrue(len(r["name_en"].strip()) > 0)
            self.assertTrue(len(r["khet"].strip()) > 0)
            polys = parse_wkt_polygons(r["wkt"])
            self.assertGreaterEqual(len(polys), 1)
            for poly in polys:
                ext_ring = poly[0]
                self.assertGreaterEqual(len(ext_ring), 4)
                # Closed ring check
                self.assertEqual(ext_ring[0], ext_ring[-1])
                for lon, lat in ext_ring:
                    self.assertTrue(100.3 <= lon <= 101.0, f"Longitude out of BKK bounds: {lon}")
                    self.assertTrue(13.4 <= lat <= 14.0, f"Latitude out of BKK bounds: {lat}")

    def test_khwaeng_station_mapping_csv_columns_and_station_coverage(self):
        self.assertTrue(self.mapping_csv.is_file(), "reference/khwaeng_station_mapping.csv must exist")
        with open(self.mapping_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))

        self.assertEqual(len(rows), 169)

        # Must include both Issue #3 fields and PR #13 (sql/create_khwaeng_hourly.sql) expected columns
        pr13_expected_cols = {
            "khwaeng",
            "khet",
            "paired_water_station_id",
            "water_station_dist_km",
            "paired_rain_station_id",
            "rain_station_dist_km",
        }
        issue3_cols = {
            "khwaeng_code",
            "name_th",
            "name_en",
            "within_radius_km",
            "min_water_boundary_dist_km",
            "containing_water_station_id",
            "water_usable_for_freeboard",
            "rain_usable_for_rainfall",
        }
        actual_cols = set(rows[0].keys())
        self.assertTrue(pr13_expected_cols.issubset(actual_cols), f"Missing PR #13 cols: {pr13_expected_cols - actual_cols}")
        self.assertTrue(issue3_cols.issubset(actual_cols), f"Missing Issue #3 cols: {issue3_cols - actual_cols}")

        water_stations = json.loads(self.water_json.read_text(encoding="utf-8"))
        all_water_ids = {int(s["api_station_id"]) for s in water_stations}

        # Every one of the 8 water stations must map to at least one ward within the 1 km radius
        # AND as a paired_water_station_id
        paired_water_ids = {int(r["paired_water_station_id"]) for r in rows}
        self.assertEqual(paired_water_ids, all_water_ids)

        within_radius_rows = [r for r in rows if r["within_radius_km"].lower() == "true"]
        self.assertGreaterEqual(len(within_radius_rows), 8)
        within_radius_station_ids = set()
        for r in within_radius_rows:
            for st_id_str in r["within_1km_water_station_ids"].split(";"):
                if st_id_str.strip():
                    within_radius_station_ids.add(int(st_id_str.strip()))
        self.assertEqual(
            within_radius_station_ids,
            all_water_ids,
            "Every one of the 8 water stations must have at least one ward within the 1 km default radius",
        )

        # Rain Station 852087 (SUSPECT_RAIN_SENSOR_OUTAGE, usable_for_rainfall=false) must never be paired
        paired_rain_ids = {int(r["paired_rain_station_id"]) for r in rows}
        self.assertNotIn(852087, paired_rain_ids)
        for r in rows:
            self.assertEqual(r["rain_usable_for_rainfall"].lower(), "true")

    def test_athena_spatial_join_sql_exists_and_uses_st_contains(self):
        self.assertTrue(self.sql_file.is_file(), "sql/spatial_join_traffy.sql must exist")
        sql_text = self.sql_file.read_text(encoding="utf-8")
        self.assertIn("ST_Contains", sql_text)
        self.assertIn("ST_GeometryFromText", sql_text)
        self.assertIn("ST_Point", sql_text)
        self.assertIn("reference.khwaeng_boundaries", sql_text)
        self.assertIn("reference.khwaeng_station_mapping", sql_text)
        self.assertIn("reference.popnix_sensor_khwaeng", sql_text)
        self.assertIn("trusted.traffy", sql_text)

        # Issue #23 Seam 3: Must point to the production S3 bucket, never legacy cs341-tuamyang-data
        self.assertNotIn("s3://cs341-tuamyang-data", sql_text)
        self.assertIn(
            "s3://tuamyang-prod-data-287785301136/reference/khwaeng_boundaries/",
            sql_text,
        )
        self.assertIn(
            "s3://tuamyang-prod-data-287785301136/reference/khwaeng_station_mapping/",
            sql_text,
        )
        self.assertIn(
            "s3://tuamyang-prod-data-287785301136/reference/popnix_sensor_khwaeng/",
            sql_text,
        )
        # M3 & m1: Document #24 dependency on create_khwaeng_hourly.sql and resolve khwaeng_code on fallback
        self.assertIn("create_khwaeng_hourly.sql", sql_text)
        self.assertIn("ward_unique_names", sql_text)

    def test_athena_ddl_columns_match_all_reference_csvs_by_position_and_types(self):
        import re
        from scripts.build_reference_spatial import validate_csv_typed_columns

        csv.field_size_limit(min(max(csv.field_size_limit(), 10_000_000), 2**31 - 1))
        sql_text = self.sql_file.read_text(encoding="utf-8")

        table_csv_pairs = [
            ("reference.khwaeng_boundaries", REFERENCE_DIR / "khwaeng_boundaries.csv"),
            ("reference.khwaeng_station_mapping", REFERENCE_DIR / "khwaeng_station_mapping.csv"),
            ("reference.popnix_sensor_khwaeng", REFERENCE_DIR / "popnix_sensor_khwaeng.csv"),
        ]
        for table_name, csv_path in table_csv_pairs:
            with self.subTest(table=table_name):
                match = re.search(
                    r"CREATE EXTERNAL TABLE IF NOT EXISTS "
                    + re.escape(table_name)
                    + r" \((.*?)\n\)\s*\nCOMMENT",
                    sql_text,
                    re.S,
                )
                self.assertIsNotNone(match, f"DDL not found for {table_name}")
                ddl_cols = []
                typed_spec = {}
                for raw_line in match.group(1).splitlines():
                    line = raw_line.strip()
                    if not line:
                        continue
                    parts = line.split()
                    col_name = parts[0]
                    col_type = parts[1].rstrip(",").upper()
                    ddl_cols.append(col_name)
                    if col_type in {"DOUBLE", "INT", "BOOLEAN"}:
                        typed_spec[col_name] = col_type

                with open(csv_path, "r", encoding="utf-8", newline="") as f:
                    rows = list(csv.DictReader(f))
                self.assertGreater(len(rows), 0)
                csv_header = list(rows[0].keys())
                self.assertEqual(
                    ddl_cols,
                    csv_header,
                    f"OpenCSVSerde positional column mismatch for {table_name}",
                )
                validate_csv_typed_columns(rows, typed_spec)


class TestKhwaengSpatialIndexSeam1(unittest.TestCase):
    """Issue #23 Seam 1: Public lookup & Traffy assignment behavior of src.spatial.KhwaengSpatialIndex."""

    @classmethod
    def setUpClass(cls):
        from src.spatial import KhwaengSpatialIndex

        cls.index = KhwaengSpatialIndex.from_csv(REFERENCE_DIR / "khwaeng_boundaries.csv")

    def test_ground_truth_bkk021_falls_in_sena_nikhom_near_anusawari(self):
        # Station 1 (BKK021: คลองลาดพร้าว วัดบางบัว) metadata says อนุสาวรีย์,
        # but coordinate (13.85402, 100.58746) physically falls in เสนานิคม (TH103002).
        hit = self.index.lookup_khwaeng(13.85402, 100.58746)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["khwaeng_code"], "TH103002")
        self.assertEqual(hit["khwaeng"], "เสนานิคม")
        self.assertEqual(hit["khet"], "จตุจักร")

        dist_to_anusawari = self.index.distance_to_khwaeng_km(13.85402, 100.58746, "TH100502")
        self.assertAlmostEqual(dist_to_anusawari, 0.0126, delta=0.002)

    def test_ground_truth_seven_anusawari_popnix_sensors(self):
        anusawari_sensors = [
            ("FL.BKA.02", 13.87642, 100.59670),
            ("FL.BKA.03", 13.87025, 100.60420),
            ("FL.BKA.04", 13.86964, 100.59336),
            ("FL.BKA.05", 13.86235, 100.58902),
            ("FL.BKA.06", 13.89022, 100.60650),
            ("FL.BKA.08", 13.87858, 100.59125),
            ("TN.BKA.01", 13.85671, 100.58920),
        ]
        for code, lat, lng in anusawari_sensors:
            with self.subTest(sensor=code):
                hit = self.index.lookup_khwaeng(lat, lng)
                self.assertIsNotNone(hit, f"{code} must match a Bangkok khwaeng")
                self.assertEqual(hit["khwaeng_code"], "TH100502")
                self.assertEqual(hit["khwaeng"], "อนุสาวรีย์")
                self.assertEqual(hit["khet"], "บางเขน")

    def test_assign_traffy_khwaeng_strict_pip_and_missing_coord_fallback(self):
        # 1. Valid coordinate in Anusawari without แขวง in address -> matched via PIP
        res_pip = self.index.assign_traffy_khwaeng(
            latitude=13.87642,
            longitude=100.59670,
            address="ถ.พหลโยธิน กรุงเทพมหานคร",
        )
        self.assertEqual(res_pip["match_method"], "PIP")
        self.assertEqual(res_pip["khwaeng_code"], "TH100502")
        self.assertEqual(res_pip["khwaeng"], "อนุสาวรีย์")
        self.assertEqual(res_pip["khet"], "บางเขน")
        self.assertIsNone(res_pip["address_khwaeng"])

        # 2. Valid coordinate outside Bangkok (Rangsit, Pathum Thani) -> UNMATCHED even if fallback_to_address=True
        res_out = self.index.assign_traffy_khwaeng(
            latitude=13.9880,
            longitude=100.6160,
            address="แขวงอนุสาวรีย์ เขตบางเขน",
            fallback_to_address=True,
        )
        self.assertEqual(res_out["match_method"], "UNMATCHED")
        self.assertIsNone(res_out["khwaeng_code"])
        self.assertIsNone(res_out["khwaeng"])

        # 3. Missing/invalid coordinates -> UNMATCHED by default, ADDRESS_FALLBACK when opted in
        res_missing_strict = self.index.assign_traffy_khwaeng(
            latitude=None,
            longitude=None,
            address="ซ.พหลโยธิน 55 แขวงอนุสาวรีย์ เขตบางเขน",
            fallback_to_address=False,
        )
        self.assertEqual(res_missing_strict["match_method"], "UNMATCHED")
        self.assertIsNone(res_missing_strict["khwaeng_code"])

        res_missing_fb = self.index.assign_traffy_khwaeng(
            latitude=float("nan"),
            longitude=None,
            address="ซ.พหลโยธิน 55 แขวงอนุสาวรีย์ เขตบางเขน",
            fallback_to_address=True,
        )
        self.assertEqual(res_missing_fb["match_method"], "ADDRESS_FALLBACK")
        self.assertEqual(res_missing_fb["khwaeng_code"], "TH100502")
        self.assertEqual(res_missing_fb["khwaeng"], "อนุสาวรีย์")
        self.assertEqual(res_missing_fb["khet"], "บางเขน")

    def test_nearest_khwaeng_validates_invalid_coords_and_known_khwaeng_names(self):
        self.assertIsNone(self.index.nearest_khwaeng(None, None))
        self.assertIsNone(self.index.nearest_khwaeng(float("nan"), 100.59))
        self.assertIsNone(self.index.nearest_khwaeng("", ""))

        nearest_rangsit = self.index.nearest_khwaeng(13.9880, 100.6160)
        self.assertIsNotNone(nearest_rangsit)
        ward_meta, dist_km = nearest_rangsit
        self.assertTrue(ward_meta["khwaeng_code"].startswith("TH10"))
        self.assertGreater(dist_km, 0.0)

        self.assertTrue(self.index.is_known_khwaeng_name("อนุสาวรีย์"))
        self.assertFalse(self.index.is_known_khwaeng_name("ทับช้าง"))
        self.assertFalse(self.index.is_known_khwaeng_name(None))


class TestPopnixSensorKhwaengSeam2(unittest.TestCase):
    """Issue #23 Seam 2: POPNIX 248 sensor -> khwaeng/khet PIP mapping & reference CSV contract."""

    def test_build_popnix_sensor_khwaeng_flags_tunnel_and_district_mismatch(self):
        from scripts.build_reference_spatial import build_popnix_sensor_khwaeng
        from src.spatial import KhwaengSpatialIndex

        index = KhwaengSpatialIndex.from_csv(REFERENCE_DIR / "khwaeng_boundaries.csv")
        sample_roads = [
            {
                "code": "FL.BKA.02",
                "name": "ถ.พหลโยธิน (ซ.พหลโยธิน 55/1)",
                "road": "ถนนพหลโยธิน",
                "district": "บางเขน",
                "lat": 13.87642,
                "lng": 100.5967,
            },
            {
                "code": "TN.BKA.01",
                "name": "อุโมงค์ทางลอดราบ 11",
                "road": "ถนนผลาสินธุ์",
                "district": "บางเขน",
                "lat": 13.85671,
                "lng": 100.5892,
            },
            {
                "code": "FL.BKA.07",
                "name": "ถ.วัชรพล (ซ. 8)",
                "road": "ถนนวัชรพล",
                "district": "เขตบางเขน",
                "lat": 13.89161,
                "lng": 100.64183,
            },
        ]
        rows, summary = build_popnix_sensor_khwaeng(index, sample_roads)
        by_code = {r["sensor_code"]: r for r in rows}

        self.assertEqual(summary["total_sensors"], 3)
        self.assertEqual(summary["pip_matched_sensors"], 3)
        self.assertEqual(summary["district_mismatch_count"], 1)

        self.assertEqual(by_code["FL.BKA.02"]["sensor_type"], "road")
        self.assertEqual(by_code["FL.BKA.02"]["khwaeng_code"], "TH100502")
        self.assertTrue(by_code["FL.BKA.02"]["district_matches_source"])

        self.assertEqual(by_code["TN.BKA.01"]["sensor_type"], "tunnel")
        self.assertEqual(by_code["TN.BKA.01"]["khwaeng_code"], "TH100502")

        self.assertEqual(by_code["FL.BKA.07"]["khwaeng_code"], "TH104203")
        self.assertEqual(by_code["FL.BKA.07"]["khwaeng"], "คลองถนน")
        self.assertEqual(by_code["FL.BKA.07"]["khet"], "สายไหม")
        self.assertFalse(by_code["FL.BKA.07"]["district_matches_source"])

    def test_popnix_sensor_khwaeng_csv_has_248_sensors_and_7_in_anusawari(self):
        csv_path = REFERENCE_DIR / "popnix_sensor_khwaeng.csv"
        self.assertTrue(csv_path.is_file(), "reference/popnix_sensor_khwaeng.csv must exist")
        with open(csv_path, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))

        self.assertEqual(len(rows), 248)
        self.assertEqual(len({r["sensor_code"] for r in rows}), 248)

        required_cols = {
            "sensor_code",
            "sensor_type",
            "name",
            "road",
            "lat",
            "lng",
            "source_district",
            "khwaeng_code",
            "khwaeng",
            "khwaeng_en",
            "khet",
            "khet_code",
            "khet_en",
            "district_matches_source",
            "boundary_dist_km",
        }
        self.assertTrue(required_cols.issubset(set(rows[0].keys())))

        for r in rows:
            self.assertTrue(r["khwaeng_code"].startswith("TH10"), f"Unmatched sensor: {r}")
            self.assertIn(r["sensor_type"], {"road", "tunnel"})

        anusawari = [r for r in rows if r["khwaeng_code"] == "TH100502"]
        self.assertEqual(
            {r["sensor_code"] for r in anusawari},
            {
                "FL.BKA.02",
                "FL.BKA.03",
                "FL.BKA.04",
                "FL.BKA.05",
                "FL.BKA.06",
                "FL.BKA.08",
                "TN.BKA.01",
            },
        )
        tunnels = [r["sensor_code"] for r in anusawari if r["sensor_type"] == "tunnel"]
        self.assertEqual(tunnels, ["TN.BKA.01"])

    def test_summarize_traffy_spatial_vs_address_comparison(self):
        from scripts.build_reference_spatial import summarize_traffy_spatial_vs_address
        from src.spatial import KhwaengSpatialIndex

        index = KhwaengSpatialIndex.from_csv(REFERENCE_DIR / "khwaeng_boundaries.csv")
        sample_reports = [
            # 1. Flood report in Anusawari WITH address khwaeng
            {
                "ticket_id": "T1",
                "latitude": 13.87642,
                "longitude": 100.59670,
                "address": "ซ.พหลโยธิน 55 แขวงอนุสาวรีย์ เขตบางเขน",
                "flood_classification": "flood",
            },
            # 2. Flood report in Anusawari WITHOUT address khwaeng (rescued by PIP!)
            {
                "ticket_id": "T2",
                "latitude": 13.87025,
                "longitude": 100.60420,
                "address": "ถนนรามอินทรา กรุงเทพมหานคร",
                "flood_classification": "flood",
            },
            # 3. Flood report outside Bangkok (Nonthaburi/Pathum Thani spillover)
            {
                "ticket_id": "T3",
                "latitude": 13.98800,
                "longitude": 100.61600,
                "address": "ต.ประชาธิปัตย์ อ.ธัญบุรี ปทุมธานี",
                "flood_classification": "flood",
            },
            # 4. Non-flood report in Sena Nikhom
            {
                "ticket_id": "T4",
                "latitude": 13.85402,
                "longitude": 100.58746,
                "address": "แขวงเสนานิคม เขตจตุจักร",
                "flood_classification": "non_flood",
            },
        ]

        summary = summarize_traffy_spatial_vs_address(sample_reports, index)
        self.assertEqual(summary["all_reports"]["total"], 4)
        self.assertEqual(summary["all_reports"]["pip_matched"], 3)
        self.assertEqual(summary["all_reports"]["address_matched"], 2)

        self.assertEqual(summary["flood_reports"]["total"], 3)
        self.assertEqual(summary["flood_reports"]["pip_matched"], 2)
        self.assertEqual(summary["flood_reports"]["outside_bangkok_coords"], 1)
        self.assertEqual(summary["flood_reports"]["address_matched"], 1)
        self.assertEqual(summary["flood_reports"]["bkk_pip_rescued_missing_address_khwaeng"], 1)

        self.assertEqual(summary["anusawari_th100502"]["flood_pip_count"], 2)
        self.assertEqual(summary["anusawari_th100502"]["flood_address_count"], 1)
        self.assertEqual(summary["anusawari_th100502"]["flood_both_anusawari"], 1)
        self.assertEqual(summary["anusawari_th100502"]["flood_pip_missing_address_khwaeng"], 1)
        self.assertEqual(summary["anusawari_th100502"]["flood_pip_neighbor_address_khwaeng"], {})

    def test_summarize_traffy_pre_extracted_branch_and_rtsd_name_gaps_m1(self):
        from scripts.build_reference_spatial import summarize_traffy_spatial_vs_address
        from src.spatial import KhwaengSpatialIndex

        index = KhwaengSpatialIndex.from_csv(REFERENCE_DIR / "khwaeng_boundaries.csv")
        # Exercises the `addr_khwaeng` pre-extracted record branch used by `--audit-traffy-window`
        cached_style_records = [
            # 1. Both PIP and address = อนุสาวรีย์
            {
                "latitude": 13.87642,
                "longitude": 100.59670,
                "addr_khwaeng": "อนุสาวรีย์",
                "flood_classification": "flood",
            },
            # 2. PIP = อนุสาวรีย์, address = neighboring ท่าแร้ง
            {
                "latitude": 13.87025,
                "longitude": 100.60420,
                "addr_khwaeng": "ท่าแร้ง",
                "flood_classification": "flood",
            },
            # 3. PIP = อนุสาวรีย์, missing address khwaeng
            {
                "latitude": 13.86964,
                "longitude": 100.59336,
                "addr_khwaeng": None,
                "flood_classification": "flood",
            },
            # 4. PIP = เสนานิคม (outside Anusawari), address says อนุสาวรีย์
            {
                "latitude": 13.85402,
                "longitude": 100.58746,
                "addr_khwaeng": "อนุสาวรีย์",
                "flood_classification": "flood",
            },
            # 5. Flood report with post-2017 BMA split name `ทับช้าง` (not in RTSD 169)
            {
                "latitude": 13.85402,
                "longitude": 100.58746,
                "addr_khwaeng": "ทับช้าง",
                "flood_classification": "flood",
            },
        ]

        summary = summarize_traffy_spatial_vs_address(cached_style_records, index)
        anu = summary["anusawari_th100502"]
        self.assertEqual(anu["flood_pip_count"], 3)
        self.assertEqual(anu["flood_address_count"], 2)
        self.assertEqual(anu["flood_both_anusawari"], 1)
        self.assertEqual(anu["flood_pip_missing_address_khwaeng"], 1)
        self.assertEqual(anu["flood_pip_neighbor_address_khwaeng"], {"ท่าแร้ง": 1})
        self.assertEqual(anu["flood_address_outside_pip_anusawari"], 1)

        gaps = summary["flood_reports_name_join_gaps_vs_rtsd_169"]
        self.assertEqual(gaps["missing_address_khwaeng"], 1)
        self.assertEqual(gaps["non_rtsd_or_misspelled_khwaeng_names"], 1)
        self.assertEqual(gaps["total_unjoinable_by_name_to_rtsd_169"], 2)
        self.assertEqual(gaps["unjoinable_pct_of_flood_reports"], 40.0)
        self.assertEqual(gaps["top_non_rtsd_or_misspelled_names"], {"ทับช้าง": 1})

    def test_update_quality_report_merges_and_discrepancy_notes_are_code_generated(self):
        import tempfile
        from scripts.build_reference_spatial import (
            build_discrepancy_notes,
            update_quality_report,
            validate_csv_typed_columns,
        )
        from src.spatial import KhwaengSpatialIndex

        index = KhwaengSpatialIndex.from_csv(REFERENCE_DIR / "khwaeng_boundaries.csv")
        water_stations = json.loads((REFERENCE_DIR / "stations_water.json").read_text(encoding="utf-8"))
        rain_stations = json.loads((REFERENCE_DIR / "stations_rain.json").read_text(encoding="utf-8"))

        notes = build_discrepancy_notes(index, water_stations, rain_stations)
        self.assertEqual(notes["bkk021_and_popnix_rain_station_1"]["pip_khwaeng_code"], "TH103002")
        self.assertAlmostEqual(
            notes["bkk021_and_popnix_rain_station_1"]["distance_to_anusawari_th100502_km"],
            0.0126,
            delta=0.001,
        )
        self.assertEqual(notes["rtsd_169_vs_bma_180_khwaengs"]["rtsd_hdx_khwaeng_count"], 169)
        self.assertEqual(notes["rtsd_169_vs_bma_180_khwaengs"]["bma_current_khwaeng_count"], 180)
        self.assertEqual(notes["rtsd_169_vs_bma_180_khwaengs"]["delta_khwaeng_count"], 11)
        self.assertFalse(notes["rtsd_169_vs_bma_180_khwaengs"]["bang_khen_study_area_affected"])

        with tempfile.TemporaryDirectory() as tmp:
            rep_path = Path(tmp) / "spatial_quality_report.json"
            update_quality_report(rep_path, {"total_bangkok_wards_loaded": 169, "discrepancy_notes": notes})
            update_quality_report(rep_path, {"traffy_final_window_spatial_vs_address": {"days_evaluated": 60}})
            merged = update_quality_report(rep_path, {"popnix_sensor_spatial_join": {"total_sensors": 248}})

            self.assertEqual(merged["total_bangkok_wards_loaded"], 169)
            self.assertEqual(merged["traffy_final_window_spatial_vs_address"]["days_evaluated"], 60)
            self.assertEqual(merged["popnix_sensor_spatial_join"]["total_sensors"], 248)
            self.assertIn("discrepancy_notes", merged)

        # Typed CSV validation (m6)
        spec = {"lat": "DOUBLE", "cnt": "INT", "flag": "BOOLEAN"}
        validate_csv_typed_columns([{"lat": 13.75, "cnt": 2, "flag": True}], spec)
        with self.assertRaises(ValueError):
            validate_csv_typed_columns([{"lat": "", "cnt": 2, "flag": True}], spec)
        with self.assertRaises(ValueError):
            validate_csv_typed_columns([{"lat": float("nan"), "cnt": 2, "flag": True}], spec)
        with self.assertRaises(ValueError):
            validate_csv_typed_columns([{"lat": 13.75, "cnt": "", "flag": True}], spec)
        with self.assertRaises(ValueError):
            validate_csv_typed_columns([{"lat": 13.75, "cnt": 2, "flag": ""}], spec)


if __name__ == "__main__":
    unittest.main()
