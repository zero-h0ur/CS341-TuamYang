"""Bangkok Khwaeng (ADM3) Spatial Lookup & Point-in-Polygon Index (Issue #23).

Stdlib-only spatial utilities shared by reference builders, curated tables (#24),
and Q1/Q2 analysis (#25). Loads Royal Thai Survey Department (RTSD / HDX COD-AB)
WKT polygons from `reference/khwaeng_boundaries.csv` with bounding-box pre-filtering
for fast coordinate-to-khwaeng resolution.
"""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

DEFAULT_BOUNDARIES_CSV = Path(__file__).resolve().parent.parent / "reference" / "khwaeng_boundaries.csv"

Ring = List[Tuple[float, float]]
PolygonRings = List[Ring]
BBox = Tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)

_KHWAENG_RE = re.compile(r"แขวง\s*([^\s,]+)")
_KHET_RE = re.compile(r"เขต\s*([^\s,]+)")


def _is_valid_coord(lat: Any, lon: Any) -> bool:
    if isinstance(lat, bool) or isinstance(lon, bool):
        return False
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        try:
            lat = float(lat)
            lon = float(lon)
        except (TypeError, ValueError):
            return False
    return (
        math.isfinite(lat)
        and math.isfinite(lon)
        and -90.0 <= float(lat) <= 90.0
        and -180.0 <= float(lon) <= 180.0
    )


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance between two WGS84 coordinates in kilometers."""
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return r * c


def _format_ring_wkt(ring: List[List[float]]) -> str:
    coords_str = ", ".join(f"{pt[0]} {pt[1]}" for pt in ring)
    return f"({coords_str})"


def geojson_geometry_to_wkt(geometry: Dict[str, Any]) -> str:
    """Convert a GeoJSON Polygon or MultiPolygon geometry dictionary to OGC WKT string."""
    gtype = geometry.get("type")
    coords = geometry.get("coordinates", [])
    if gtype == "Polygon":
        rings_str = ", ".join(_format_ring_wkt(ring) for ring in coords)
        return f"POLYGON ({rings_str})"
    if gtype == "MultiPolygon":
        polys_str = ", ".join(
            "(" + ", ".join(_format_ring_wkt(ring) for ring in poly) + ")"
            for poly in coords
        )
        return f"MULTIPOLYGON ({polys_str})"
    raise ValueError(f"Unsupported GeoJSON geometry type for WKT conversion: {gtype}")


def _parse_wkt_rings(rings_body: str) -> PolygonRings:
    ring_matches = re.findall(r"\(([^()]+)\)", rings_body)
    if not ring_matches:
        raise ValueError("No coordinate rings found in WKT")
    rings: PolygonRings = []
    for rm in ring_matches:
        pts: Ring = []
        for pair in rm.split(","):
            parts = pair.strip().split()
            if len(parts) < 2:
                raise ValueError(f"Invalid coordinate pair in WKT: {pair!r}")
            lon = float(parts[0])
            lat = float(parts[1])
            pts.append((lon, lat))
        if len(pts) < 4:
            raise ValueError("WKT linear ring must have at least 4 points")
        rings.append(pts)
    return rings


def parse_wkt_polygons(wkt: str) -> List[PolygonRings]:
    """Parse a WKT POLYGON or MULTIPOLYGON string into polygons of (lon, lat) rings."""
    text = (wkt or "").strip()
    if text.upper().startswith("POLYGON"):
        body = text[len("POLYGON") :].strip()
        if not (body.startswith("((") and body.endswith("))")):
            raise ValueError("Malformed POLYGON WKT")
        inner = body[1:-1].strip()
        return [_parse_wkt_rings(inner)]
    if text.upper().startswith("MULTIPOLYGON"):
        body = text[len("MULTIPOLYGON") :].strip()
        if not (body.startswith("(((") and body.endswith(")))")):
            raise ValueError("Malformed MULTIPOLYGON WKT")
        inner = body[1:-1].strip()
        poly_chunks = re.split(r"\)\s*\)\s*,\s*\(\s*\(", inner)
        polygons: List[PolygonRings] = []
        for chunk in poly_chunks:
            c = chunk.strip()
            if not c.startswith("(("):
                c = "((" + c.lstrip("(")
            if not c.endswith("))"):
                c = c.rstrip(")") + "))"
            polygons.append(_parse_wkt_rings(c[1:-1].strip()))
        return polygons
    raise ValueError(f"WKT must start with POLYGON or MULTIPOLYGON: {text[:40]}")


def _point_in_ring(lon: float, lat: float, ring: Ring) -> bool:
    """Half-open ray-casting point-in-ring test.

    Exact ring vertices (within 1e-12 deg) return True; non-vertex boundary edges
    follow standard half-open upward/downward crossing semantics (bottom and left
    edges of an axis-aligned box test True; top and right edges test False).
    Note: Athena/Trino `ST_Contains` strictly excludes polygon boundaries, so a
    point lying on an exact boundary segment can differ between Python and SQL.
    """
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if abs(lon - xi) < 1e-12 and abs(lat - yi) < 1e-12:
            return True
        intersect = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / (yj - yi) + xi
        )
        if intersect:
            inside = not inside
        j = i
    return inside


def point_in_single_polygon(lon: float, lat: float, rings: PolygonRings) -> bool:
    """Return True if (lon, lat) is in exterior ring `rings[0]` and outside all hole rings.

    Exterior vertices are treated as inside, whereas points inside or on exact
    vertices of interior hole rings (`rings[1:]`) are excluded (return False).
    """
    if not rings:
        return False
    if not _point_in_ring(lon, lat, rings[0]):
        return False
    for hole in rings[1:]:
        if _point_in_ring(lon, lat, hole):
            return False
    return True


def point_in_wkt(lat: float, lon: float, wkt: str) -> bool:
    """Return True if (lat, lon) lies inside the WKT POLYGON / MULTIPOLYGON."""
    polygons = parse_wkt_polygons(wkt)
    return any(point_in_single_polygon(lon, lat, poly) for poly in polygons)


def _point_to_segment_dist_km(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float
) -> float:
    cos_lat = math.cos(math.radians(py))
    dx = (x2 - x1) * cos_lat
    dy = y2 - y1
    if dx == 0.0 and dy == 0.0:
        return haversine_km(py, px, y1, x1)
    t = ((px - x1) * cos_lat * dx + (py - y1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    proj_lon = x1 + t * (x2 - x1)
    proj_lat = y1 + t * (y2 - y1)
    return haversine_km(py, px, proj_lat, proj_lon)


def point_to_polygons_distance_km(lat: float, lon: float, polygons: List[PolygonRings]) -> float:
    if any(point_in_single_polygon(lon, lat, poly) for poly in polygons):
        return 0.0
    min_d = float("inf")
    for poly in polygons:
        for ring in poly:
            for i in range(len(ring) - 1):
                d = _point_to_segment_dist_km(
                    lon, lat, ring[i][0], ring[i][1], ring[i + 1][0], ring[i + 1][1]
                )
                if d < min_d:
                    min_d = d
    return min_d


def point_to_wkt_distance_km(lat: float, lon: float, wkt: str) -> float:
    """Return minimum distance in km from (lat, lon) to a WKT polygon (0.0 if inside)."""
    polygons = parse_wkt_polygons(wkt)
    return point_to_polygons_distance_km(lat, lon, polygons)


def _compute_bbox(polygons: List[PolygonRings]) -> BBox:
    min_lon = float("inf")
    min_lat = float("inf")
    max_lon = float("-inf")
    max_lat = float("-inf")
    for poly in polygons:
        for ring in poly:
            for lon, lat in ring:
                if lon < min_lon:
                    min_lon = lon
                if lon > max_lon:
                    max_lon = lon
                if lat < min_lat:
                    min_lat = lat
                if lat > max_lat:
                    max_lat = lat
    return (min_lon, min_lat, max_lon, max_lat)


def extract_address_khwaeng_khet(address: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Extract (khwaeng, khet) from a Thai address string without leading prefixes."""
    if not address or not isinstance(address, str):
        return None, None
    m_kh = _KHWAENG_RE.search(address)
    m_khet = _KHET_RE.search(address)
    khwaeng = m_kh.group(1).strip() if m_kh and m_kh.group(1).strip() else None
    khet = m_khet.group(1).strip() if m_khet and m_khet.group(1).strip() else None
    return khwaeng, khet


class KhwaengSpatialIndex:
    """Bounding-box accelerated point-in-polygon index over Bangkok RTSD khwaengs."""

    def __init__(self, wards: Iterable[Dict[str, Any]]):
        self._entries: List[Tuple[Dict[str, Any], BBox, List[PolygonRings]]] = []
        self._by_code: Dict[str, Tuple[Dict[str, Any], BBox, List[PolygonRings]]] = {}
        self._by_name_khet: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._by_name_only: Dict[str, List[Dict[str, Any]]] = {}

        g_min_lon = float("inf")
        g_min_lat = float("inf")
        g_max_lon = float("-inf")
        g_max_lat = float("-inf")

        for raw in wards:
            polygons = parse_wkt_polygons(raw["wkt"])
            bbox = _compute_bbox(polygons)
            meta = {
                "khwaeng_code": str(raw["khwaeng_code"]).strip(),
                "khwaeng": str(raw["name_th"]).strip(),
                "name_th": str(raw["name_th"]).strip(),
                "name_en": str(raw["name_en"]).strip(),
                "khet": str(raw["khet"]).strip(),
                "khet_code": str(raw["khet_code"]).strip(),
                "khet_en": str(raw["khet_en"]).strip(),
                "center_lat": float(raw["center_lat"]),
                "center_lon": float(raw["center_lon"]),
                "area_sqkm": float(raw["area_sqkm"]),
            }
            entry = (meta, bbox, polygons)
            self._entries.append(entry)
            self._by_code[meta["khwaeng_code"]] = entry
            self._by_name_khet[(meta["khwaeng"], meta["khet"])] = meta
            self._by_name_only.setdefault(meta["khwaeng"], []).append(meta)

            if bbox[0] < g_min_lon:
                g_min_lon = bbox[0]
            if bbox[1] < g_min_lat:
                g_min_lat = bbox[1]
            if bbox[2] > g_max_lon:
                g_max_lon = bbox[2]
            if bbox[3] > g_max_lat:
                g_max_lat = bbox[3]

        self._global_bbox: BBox = (g_min_lon, g_min_lat, g_max_lon, g_max_lat)

    @classmethod
    def from_csv(cls, csv_path: Optional[Path] = None) -> "KhwaengSpatialIndex":
        path = Path(csv_path) if csv_path is not None else DEFAULT_BOUNDARIES_CSV
        try:
            csv.field_size_limit(min(max(csv.field_size_limit(), 10_000_000), 2**31 - 1))
        except OverflowError:
            csv.field_size_limit(10_000_000)
        with open(path, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        return cls(rows)

    @property
    def ward_count(self) -> int:
        return len(self._entries)

    def is_known_khwaeng_name(self, khwaeng_name: Optional[str]) -> bool:
        """Return True if `khwaeng_name` matches one of the official RTSD `name_th` entries."""
        if not khwaeng_name or not isinstance(khwaeng_name, str):
            return False
        return khwaeng_name.strip() in self._by_name_only

    def list_wards_metadata(self) -> List[Dict[str, Any]]:
        """Return shallow copies of all loaded ward metadata dicts in index order."""
        return [dict(meta) for meta, _bbox, _polys in self._entries]

    def lookup_khwaeng(self, lat: Any, lon: Any) -> Optional[Dict[str, Any]]:
        """Return matched Bangkok khwaeng metadata dict for (lat, lon), or None."""
        if not _is_valid_coord(lat, lon):
            return None
        f_lat = float(lat)
        f_lon = float(lon)
        g_min_lon, g_min_lat, g_max_lon, g_max_lat = self._global_bbox
        if not (g_min_lon <= f_lon <= g_max_lon and g_min_lat <= f_lat <= g_max_lat):
            return None

        for meta, (min_lon, min_lat, max_lon, max_lat), polygons in self._entries:
            if not (min_lon <= f_lon <= max_lon and min_lat <= f_lat <= max_lat):
                continue
            if any(point_in_single_polygon(f_lon, f_lat, poly) for poly in polygons):
                return dict(meta)
        return None

    def distance_to_khwaeng_km(self, lat: float, lon: float, khwaeng_code: str) -> float:
        """Return boundary distance in km from (lat, lon) to the specified khwaeng (0.0 if inside)."""
        entry = self._by_code.get(khwaeng_code)
        if entry is None:
            raise KeyError(f"Unknown khwaeng_code: {khwaeng_code}")
        return point_to_polygons_distance_km(float(lat), float(lon), entry[2])

    def nearest_khwaeng(self, lat: Any, lon: Any) -> Optional[Tuple[Dict[str, Any], float]]:
        """Return (nearest_ward_meta, boundary_dist_km) for valid (lat, lon), or None if invalid."""
        if not _is_valid_coord(lat, lon):
            return None
        hit = self.lookup_khwaeng(lat, lon)
        if hit is not None:
            return hit, 0.0
        f_lat = float(lat)
        f_lon = float(lon)
        best_meta: Optional[Dict[str, Any]] = None
        best_dist = float("inf")
        for meta, _bbox, polygons in self._entries:
            d = point_to_polygons_distance_km(f_lat, f_lon, polygons)
            if d < best_dist:
                best_dist = d
                best_meta = meta
        if best_meta is None:
            raise RuntimeError("KhwaengSpatialIndex is empty")
        return dict(best_meta), best_dist

    def _resolve_address_meta(
        self, addr_khwaeng: Optional[str], addr_khet: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        if not addr_khwaeng:
            return None
        if addr_khet and (addr_khwaeng, addr_khet) in self._by_name_khet:
            return dict(self._by_name_khet[(addr_khwaeng, addr_khet)])
        candidates = self._by_name_only.get(addr_khwaeng, [])
        if len(candidates) == 1:
            return dict(candidates[0])
        return None

    def assign_traffy_khwaeng(
        self,
        latitude: Any,
        longitude: Any,
        address: Optional[str] = None,
        fallback_to_address: bool = False,
    ) -> Dict[str, Any]:
        """Assign a Bangkok khwaeng to a Traffy report using strict PIP first.

        - Valid (latitude, longitude): matched via strict PIP against the 169 RTSD polygons.
          If outside Bangkok polygons, returns match_method='UNMATCHED' without falling back
          to address text (preventing out-of-province coordinates from polluting Bangkok counts).
        - Missing/invalid coordinates: returns 'UNMATCHED' unless fallback_to_address=True
          and `address` contains an extractable `แขวง...`.
        """
        addr_khwaeng, addr_khet = extract_address_khwaeng_khet(address)
        valid_coords = _is_valid_coord(latitude, longitude)

        if valid_coords:
            hit = self.lookup_khwaeng(latitude, longitude)
            if hit is not None:
                return {
                    "khwaeng_code": hit["khwaeng_code"],
                    "khwaeng": hit["khwaeng"],
                    "khet": hit["khet"],
                    "khet_code": hit["khet_code"],
                    "match_method": "PIP",
                    "has_valid_coordinates": True,
                    "address_khwaeng": addr_khwaeng,
                    "address_khet": addr_khet,
                }
            return {
                "khwaeng_code": None,
                "khwaeng": None,
                "khet": None,
                "khet_code": None,
                "match_method": "UNMATCHED",
                "has_valid_coordinates": True,
                "address_khwaeng": addr_khwaeng,
                "address_khet": addr_khet,
            }

        if fallback_to_address and addr_khwaeng:
            resolved = self._resolve_address_meta(addr_khwaeng, addr_khet)
            if resolved is not None:
                return {
                    "khwaeng_code": resolved["khwaeng_code"],
                    "khwaeng": resolved["khwaeng"],
                    "khet": resolved["khet"],
                    "khet_code": resolved["khet_code"],
                    "match_method": "ADDRESS_FALLBACK",
                    "has_valid_coordinates": False,
                    "address_khwaeng": addr_khwaeng,
                    "address_khet": addr_khet,
                }
            return {
                "khwaeng_code": None,
                "khwaeng": addr_khwaeng,
                "khet": addr_khet,
                "khet_code": None,
                "match_method": "ADDRESS_FALLBACK",
                "has_valid_coordinates": False,
                "address_khwaeng": addr_khwaeng,
                "address_khet": addr_khet,
            }

        return {
            "khwaeng_code": None,
            "khwaeng": None,
            "khet": None,
            "khet_code": None,
            "match_method": "UNMATCHED",
            "has_valid_coordinates": False,
            "address_khwaeng": addr_khwaeng,
            "address_khet": addr_khet,
        }


_DEFAULT_INDEX: Optional[KhwaengSpatialIndex] = None


def get_default_spatial_index() -> KhwaengSpatialIndex:
    """Lazily load and cache the default Bangkok KhwaengSpatialIndex."""
    global _DEFAULT_INDEX
    if _DEFAULT_INDEX is None:
        _DEFAULT_INDEX = KhwaengSpatialIndex.from_csv()
    return _DEFAULT_INDEX
