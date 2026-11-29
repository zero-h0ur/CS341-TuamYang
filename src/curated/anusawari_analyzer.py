"""Analysis & Chart Generator for Khwaeng Anusawari (Issue #25).

Owners:
- Nustapark (@nustapark6709650334) — Q1 (Rain & Canal Freeboard -> Road Standing Water & Event Durations)
- Ronnakrit (@ronnakrit303) — Q2 (Traffy Flood Complaints vs Road Sensor Coverage & >500m Hotspots)

Strictly enforces all Issue #25 data agreements:
- Excludes start_censored=True (Event 1: 2026-09-29 15:00 - 2026-10-02 18:00) from duration statistics in Q1,
  while retaining it for narrative analysis of the Sep 30 - Oct 3 main event.
- Formats all 20 cm readings as "≥ 20 ซม." (sensor ceiling); never computes mean depth_cm.
- Separates tunnel sensor TN.BKA.01 (active from 2026-10-29) from the 6 regular road sensors (FL.BKA.*).
- Highlights the Sep 30 - Oct 3 and Oct 14 - 16 case studies using the curated tables.
- Generates 4 publication-ready SVG charts and reproducible JSON/CSV/Markdown artifacts in evidence/analysis/.
"""

from __future__ import annotations

import csv
import math
from html import escape
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from scripts.build_reference_spatial import haversine_km, parse_wkt_polygons
from src.curated.anusawari_builder import (
    HOTSPOT_GRID_DEG,
    PUBLIC_DISTANCE_STEP_M,
    STUDY_KHWAENG,
    TUNNEL_SENSOR_CODE,
    _format_depth_display,
)
from src.validation.rules import POPNIX_DEPTH_CEILING_CM


def _quantile_summary(values: List[float]) -> Dict[str, Optional[float]]:
    if not values:
        return {"count": 0, "min": None, "p25": None, "median": None, "p75": None, "max": None}
    s = sorted(float(v) for v in values)
    n = len(s)

    def _pct(p: float) -> float:
        idx = (n - 1) * p
        lo = int(idx)
        hi = min(lo + 1, n - 1)
        frac = idx - lo
        return round(s[lo] * (1.0 - frac) + s[hi] * frac, 2)

    return {
        "count": n,
        "min": round(s[0], 2),
        "p25": _pct(0.25),
        "median": _pct(0.50),
        "p75": _pct(0.75),
        "max": round(s[-1], 2),
    }


class AnusawariAnalyzer:
    """Computes Q1 and Q2 analytical results and generates SVG charts for Issue #25."""

    def __init__(
        self,
        anusawari_hourly: List[Dict[str, Any]],
        flood_events: List[Dict[str, Any]],
        traffy_sensor_coverage: List[Dict[str, Any]],
        sensors_meta: Dict[str, Dict[str, Any]],
        spatial_comparison: Optional[Dict[str, int]] = None,
    ):
        self.hourly = anusawari_hourly
        self.events = flood_events
        self.coverage = traffy_sensor_coverage
        self.sensors_meta = sensors_meta
        self.spatial_comparison = spatial_comparison or {}

    def analyze_q1(self) -> Dict[str, Any]:
        """Q1: Compare hours with rain that resulted in standing water vs hours with rain that stayed dry,
        determine r1h/r3h ranges where >= 10 cm standing water appears, evaluate canal BKK021 freeboard interaction,
        separate tunnel TN.BKA.01 from regular road sensors, and summarize flood_events durations
        (excluding start_censored=True).
        """
        # 1. Compare hours with rain (r1h > 0 or r3h > 0) by road standing water outcome
        # Separate regular road sensors (max_road_depth_cm) from tunnel (tunnel_depth_cm)
        rain_road_dry: List[Dict[str, Any]] = []
        rain_road_slight_1_9cm: List[Dict[str, Any]] = []
        rain_road_wet_10_19cm: List[Dict[str, Any]] = []
        rain_road_ceiling_20cm: List[Dict[str, Any]] = []
        all_road_wet_10cm_plus: List[Dict[str, Any]] = []

        # Joint canal freeboard x rain matrix
        matrix_counts: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {"hours": 0, "wet_hours_any": 0, "wet_hours_10cm_plus": 0, "ceiling_20cm_hours": 0}
        )

        for r in self.hourly:
            if r["road_sensors_usable"] <= 0:
                continue
            r1h = r.get("r1h_mm")
            r3h = r.get("r3h_mm")
            fb = r.get("min_freeboard_m")
            road_d = r.get("max_road_depth_cm")
            if road_d is None:
                continue

            has_rain = (r1h is not None and r1h > 0.0) or (r3h is not None and r3h > 0.0)
            if road_d >= 10.0:
                all_road_wet_10cm_plus.append(r)

            if has_rain:
                if road_d < 1.0:
                    rain_road_dry.append(r)
                elif road_d < 10.0:
                    rain_road_slight_1_9cm.append(r)
                elif road_d < POPNIX_DEPTH_CEILING_CM:
                    rain_road_wet_10_19cm.append(r)
                else:
                    rain_road_ceiling_20cm.append(r)

            # Classify joint regime
            fb_regime = (
                "canal_overflow_fb<=0m"
                if (fb is not None and fb <= 0.0)
                else (
                    "canal_high_0<fb<=0.3m"
                    if (fb is not None and fb <= 0.3)
                    else ("canal_normal_fb>0.3m" if fb is not None else "no_canal_telemetry")
                )
            )
            rain_regime = (
                "no_rain_r3h==0"
                if (r3h is not None and r3h == 0.0)
                else (
                    "light_rain_0<r3h<5mm"
                    if (r3h is not None and r3h < 5.0)
                    else ("mod_heavy_rain_r3h>=5mm" if r3h is not None else "no_rain_telemetry")
                )
            )
            m_key = f"{fb_regime} | {rain_regime}"
            m_bucket = matrix_counts[m_key]
            m_bucket["hours"] += 1
            if road_d >= 1.0:
                m_bucket["wet_hours_any"] += 1
            if road_d >= 10.0:
                m_bucket["wet_hours_10cm_plus"] += 1
            if road_d >= POPNIX_DEPTH_CEILING_CM:
                m_bucket["ceiling_20cm_hours"] += 1

        rain_road_wet_10cm_all = rain_road_wet_10_19cm + rain_road_ceiling_20cm

        def _summarize_rain_group(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
            r1_vals = [float(x["r1h_mm"]) for x in rows if x.get("r1h_mm") is not None]
            r3_vals = [float(x["r3h_mm"]) for x in rows if x.get("r3h_mm") is not None]
            fb_vals = [float(x["min_freeboard_m"]) for x in rows if x.get("min_freeboard_m") is not None]
            return {
                "hours_count": len(rows),
                "r1h_mm": _quantile_summary(r1_vals),
                "r3h_mm": _quantile_summary(r3_vals),
                "canal_freeboard_m": _quantile_summary(fb_vals),
                "canal_overflow_hours": sum(1 for x in rows if x.get("is_overflow")),
            }

        # 2. Separate Tunnel TN.BKA.01 vs Regular Road Sensors (FL.BKA.02..08)
        tunnel_rows = [r for r in self.hourly if r.get("tunnel_depth_cm") is not None]
        tunnel_wet_rows = [r for r in tunnel_rows if float(r["tunnel_depth_cm"]) >= 1.0]
        road_valid_rows = [r for r in self.hourly if r.get("max_road_depth_cm") is not None]
        road_wet_rows = [r for r in road_valid_rows if float(r["max_road_depth_cm"]) >= 1.0]

        tunnel_vs_roads = {
            "regular_road_sensors": {
                "sensor_codes": sorted(c for c in self.sensors_meta if c != TUNNEL_SENSOR_CODE),
                "sensor_count": sum(code != TUNNEL_SENSOR_CODE for code in self.sensors_meta),
                "active_window": (
                    [road_valid_rows[0]["ts_bkk"], road_valid_rows[-1]["ts_bkk"]] if road_valid_rows else None
                ),
                "usable_hours": len(road_valid_rows),
                "wet_hours_ge_1cm": len(road_wet_rows),
                "wet_hours_ge_10cm": sum(1 for r in road_valid_rows if float(r["max_road_depth_cm"]) >= 10.0),
                "hours_at_ceiling_ge_20cm": sum(
                    1 for r in road_valid_rows if float(r["max_road_depth_cm"]) >= POPNIX_DEPTH_CEILING_CM
                ),
                "max_depth_display": _format_depth_display(
                    max((float(r["max_road_depth_cm"]) for r in road_valid_rows), default=None)
                ),
            },
            "tunnel_sensor_TN_BKA_01": {
                "sensor_code": TUNNEL_SENSOR_CODE,
                "sensor_name": self.sensors_meta.get(TUNNEL_SENSOR_CODE, {}).get("name", "อุโมงค์ทางลอดราบ 11"),
                "active_from_bkk": tunnel_rows[0]["ts_bkk"] if tunnel_rows else None,
                "usable_hours": len(tunnel_rows),
                "wet_hours_ge_1cm": len(tunnel_wet_rows),
                "wet_hours_ge_10cm": sum(1 for r in tunnel_rows if float(r["tunnel_depth_cm"]) >= 10.0),
                "max_depth_cm": max((float(r["tunnel_depth_cm"]) for r in tunnel_rows), default=None),
                "max_depth_display": _format_depth_display(
                    max((float(r["tunnel_depth_cm"]) for r in tunnel_rows), default=None)
                ),
                "first_observed_hour": tunnel_rows[0]["ts_bkk"] if tunnel_rows else None,
            },
        }

        # 3. Main Event Case Study: 2026-09-30 to 2026-10-03
        main_event_days = ["2026-09-30", "2026-10-01", "2026-10-02", "2026-10-03"]
        main_event_daily: List[Dict[str, Any]] = []
        for d_str in main_event_days:
            d_rows = [r for r in self.hourly if r["dt"] == d_str]
            fbs = [float(r["min_freeboard_m"]) for r in d_rows if r.get("min_freeboard_m") is not None]
            r1s = [float(r["r1h_mm"]) for r in d_rows if r.get("r1h_mm") is not None]
            r3s = [float(r["r3h_mm"]) for r in d_rows if r.get("r3h_mm") is not None]
            wet_h = [r for r in d_rows if (r.get("max_road_depth_cm") or 0) >= 1.0]
            max_d = max((float(r["max_road_depth_cm"]) for r in d_rows if r.get("max_road_depth_cm") is not None), default=None)
            main_event_daily.append({
                "dt": d_str,
                "min_freeboard_m": round(min(fbs), 3) if fbs else None,
                "canal_overflow_hours": sum(1 for r in d_rows if r.get("is_overflow")),
                "rain_daily_sum_r1h_mm": round(sum(r1s), 1) if r1s else None,
                "peak_r1h_mm": round(max(r1s), 1) if r1s else None,
                "peak_r3h_mm": round(max(r3s), 1) if r3s else None,
                "road_wet_hours": len(wet_h),
                "road_wet_10cm_hours": sum(1 for r in d_rows if (r.get("max_road_depth_cm") or 0) >= 10.0),
                "road_ceiling_20cm_hours": sum(
                    1 for r in d_rows if (r.get("max_road_depth_cm") or 0) >= POPNIX_DEPTH_CEILING_CM
                ),
                "max_road_depth_display": _format_depth_display(max_d),
                "wet_window_hours": (
                    f"{wet_h[0]['hour']:02d}:00–{wet_h[-1]['hour']:02d}:00" if wet_h else "ไม่มีน้ำขัง"
                ),
                "traffy_flood_reports": sum(r["flood_reports"] for r in d_rows),
                "traffy_total_reports": sum(r["total_reports"] for r in d_rows),
            })

        # 4. Flood events duration summary (CRITICAL: exclude start_censored=True)
        uncensored_events = [e for e in self.events if not e.get("start_censored", False)]
        censored_events = [e for e in self.events if e.get("start_censored", False)]

        uncensored_durations = [float(e["duration_hours"]) for e in uncensored_events]
        uncensored_wet_hours = [float(e["wet_hours_count"]) for e in uncensored_events]
        uncensored_ge_10cm = [e for e in uncensored_events if (e.get("max_depth_cm") or 0) >= 10.0]
        duration_stats = _quantile_summary(uncensored_durations)
        dry = _summarize_rain_group(rain_road_dry)
        deep = _summarize_rain_group(rain_road_ceiling_20cm)
        study_window = (
            f"{self.hourly[0]['ts_bkk'][:16]} ถึง {self.hourly[-1]['ts_bkk'][:16]} "
            f"({len(self.hourly):,} ชม.)"
        ).replace("T", " ") if self.hourly else None

        return {
            "question": (
                "Q1: เมื่อฝนตกในแขวงอนุสาวรีย์ ปริมาณฝน (r1h/r3h) และระยะพ้นตลิ่งคลองบางบัว (BKK021 freeboard) "
                "ระดับใดที่ทำให้เกิดน้ำขังบนถนนตั้งแต่ 10 ซม. ขึ้นไป และเมื่อเกิดน้ำขังแล้วกินเวลานานกี่ชั่วโมง?"
            ),
            "study_window": study_window,
            "rain_hours_comparison_by_road_depth": {
                "rain_but_road_dry_0cm": dry,
                "rain_and_road_slight_1_to_9cm": _summarize_rain_group(rain_road_slight_1_9cm),
                "rain_and_road_flooded_10_to_19cm": _summarize_rain_group(rain_road_wet_10_19cm),
                "rain_and_road_at_ceiling_ge_20cm": deep,
                "rain_and_road_ge_10cm_combined": _summarize_rain_group(rain_road_wet_10cm_all),
            },
            "canal_freeboard_and_rain_interaction": dict(sorted(matrix_counts.items())),
            "tunnel_vs_regular_roads": tunnel_vs_roads,
            "main_event_sep30_oct03": {
                "description": "เหตุการณ์ 30 ก.ย. – 3 ต.ค. 2569 เปรียบเทียบฝน ระดับคลอง และน้ำขังบนถนนรายวัน",
                "daily_breakdown": main_event_daily,
            },
            "flood_events_summary": {
                "total_events_detected": len(self.events),
                "excluded_start_censored_count": len(censored_events),
                "excluded_start_censored_events": [
                    {
                        "event_id": e["event_id"],
                        "start_ts_bkk": e["start_ts_bkk"],
                        "end_ts_bkk": e["end_ts_bkk"],
                        "observed_duration_hours": e["duration_hours"],
                        "observed_wet_hours": e["wet_hours_count"],
                        "max_depth_display": e["max_depth_display"],
                        "min_freeboard_m": e["min_freeboard_m"],
                        "reason_excluded_from_duration_stats": (
                            "start_censored=True: พบว่ามีน้ำขังตั้งแต่ชั่วโมงแรกของชุดข้อมูล จึงไม่ทราบเวลาเริ่มจริง"
                        ),
                    }
                    for e in censored_events
                ],
                "uncensored_events_count": len(uncensored_events),
                "uncensored_duration_hours_stats": duration_stats,
                "uncensored_wet_hours_stats": _quantile_summary(uncensored_wet_hours),
                "uncensored_events_reaching_10cm_count": len(uncensored_ge_10cm),
                "uncensored_events_reaching_ceiling_20cm_count": sum(
                    1 for e in uncensored_events if e.get("depth_censored")
                ),
                "uncensored_ge_10cm_duration_hours_stats": _quantile_summary(
                    [float(e["duration_hours"]) for e in uncensored_ge_10cm]
                ),
            },
            "key_findings": [
                f"ใน {deep['hours_count']} ชั่วโมงที่มีฝนและถนนมีน้ำขัง ≥ 20 ซม. "
                f"คลองแตะหรือสูงกว่าขอบตลิ่ง {deep['canal_overflow_hours']} ชั่วโมง "
                f"ฝนรายชั่วโมงของกลุ่มนี้มีค่ากลาง {deep['r1h_mm']['median']} มม."
                if deep["hours_count"] else "ช่วงที่ศึกษายังไม่พบฝนร่วมกับน้ำบนถนน ≥ 20 ซม.",
                f"กลุ่มฝนตกที่ถนนต่ำกว่า 1 ซม. มี {dry['hours_count']} ชั่วโมง "
                f"และฝนสะสม 3 ชั่วโมงมีค่ากลาง {dry['r3h_mm']['median']} มม."
                if dry["hours_count"] else "ช่วงที่ศึกษายังไม่พบชั่วโมงที่มีฝนและน้ำบนถนนต่ำกว่า 1 ซม.",
                f"จาก {duration_stats['count']} เหตุการณ์ที่ใช้สรุประยะเวลา "
                f"ช่วงระหว่างชั่วโมงแรกถึงสุดท้ายที่ตรวจพบมีค่ากลาง {duration_stats['median']} ชั่วโมง"
                if uncensored_durations else "ไม่มีเหตุการณ์ที่ใช้สรุประยะเวลาได้",
                "ผลนี้อธิบายสิ่งที่พบร่วมกันในชั่วโมงเดียวกัน การหาเกณฑ์ฝนช่วงเริ่มน้ำขัง "
                "ต้องแยกวิเคราะห์ชั่วโมงแรกที่แตะเกณฑ์เพิ่มเติม",
            ],
            "limitations": [
                "ระยะเวลาคำนวณจากชั่วโมงแรกถึงชั่วโมงสุดท้ายที่ตรวจพบในแต่ละเหตุการณ์ อาจมีช่วงเว้นระหว่างชั่วโมงที่ตรวจพบ",
                "เหตุการณ์ที่พบตั้งแต่ชั่วโมงแรกของชุดข้อมูลถูกตัดออกจากสถิติระยะเวลา เพราะไม่ทราบเวลาเริ่มจริง",
                f"จำนวนเหตุการณ์น้ำขังที่ไม่ถูกตัดเวลาเริ่มมี {len(uncensored_events)} ครั้ง (รวมทั้งหมด {len(self.events)} ครั้ง) ซึ่งไม่มากพอสำหรับการสรุปนัยสำคัญเชิงสถิติขั้นสูง จึงรายงานเป็นช่วงค่า (min/IQR/median/max) และกรณีศึกษา",
                "เพดานการวัดความลึกของเซ็นเซอร์ถนนอยู่ที่ 20 ซม. (depth_censored = True) จึงต้องรายงานเป็น '≥ 20 ซม.' ไม่สามารถหาค่าเฉลี่ยความลึกหรือเปรียบเทียบความรุนแรงเหนือ 20 ซม. ได้",
            ],
        }

    def analyze_q2(self) -> Dict[str, Any]:
        """Q2: Proportion of Traffy flood complaints in Khwaeng Anusawari that occurred when road sensors
        detected water (exact hour and +-1h, comparing point-in-polygon vs address name extraction),
        the Oct 14-16 case study, and spatial hotspots of complaints > 500m from the nearest road sensor.
        """
        total_pip = len(self.coverage)
        kh_wet_exact = sum(1 for r in self.coverage if r["khwaeng_sensor_status_at_report"] == "wet")
        kh_wet_pm1h = sum(1 for r in self.coverage if r["khwaeng_sensor_status_pm1h"] == "wet")
        nearest_wet_exact = sum(1 for r in self.coverage if r["nearest_sensor_status_at_report"] == "wet")
        nearest_wet_pm1h = sum(1 for r in self.coverage if r["nearest_sensor_status_pm1h"] == "wet")

        # Address-name subset of the point-in-polygon reports.
        addr_rows = [r for r in self.coverage if r.get("address_has_anusawari")]
        addr_total = len(addr_rows)
        addr_kh_wet_pm1h = sum(1 for r in addr_rows if r["khwaeng_sensor_status_pm1h"] == "wet")

        beyond_500m = [r for r in self.coverage if r["is_beyond_500m"]]
        within_500m = [r for r in self.coverage if not r["is_beyond_500m"]]

        dists_m = [float(r["nearest_sensor_dist_m"]) for r in self.coverage]

        # Case study: Oct 14 - 16, 2026
        oct14_16_days = ["2026-10-14", "2026-10-15", "2026-10-16"]
        oct14_16_daily = []
        for d_str in oct14_16_days:
            d_hr = [r for r in self.hourly if r["dt"] == d_str]
            d_rep = [r for r in self.coverage if r["report_date_bkk"] == d_str]
            d_rep_addr = [r for r in d_rep if r.get("address_has_anusawari")]
            oct14_16_daily.append({
                "dt": d_str,
                "traffy_flood_reports_pip": len(d_rep),
                "traffy_flood_reports_address": len(d_rep_addr),
                "sensor_wet_hours": sum(1 for r in d_hr if r["sensors_wet_count"] > 0),
                "max_depth_display": _format_depth_display(
                    max((float(r["max_depth_cm"]) for r in d_hr if r.get("max_depth_cm") is not None), default=None)
                ),
                "reports_when_khwaeng_sensor_wet_pm1h": sum(
                    1 for r in d_rep if r["khwaeng_sensor_status_pm1h"] == "wet"
                ),
                "reports_beyond_500m": sum(1 for r in d_rep if r["is_beyond_500m"]),
                "median_dist_to_sensor_m": _quantile_summary([float(r["nearest_sensor_dist_m"]) for r in d_rep])["median"],
            })

        grid_clusters: Dict[Tuple[float, float], List[Dict[str, Any]]] = defaultdict(list)
        for r in beyond_500m:
            grid_clusters[(r["grid_latitude"], r["grid_longitude"])].append(r)

        ranked = sorted(
            ((cell, items) for cell, items in grid_clusters.items() if len(items) >= 3),
            key=lambda pair: (-len(pair[1]), pair[0]),
        )
        hotspots: List[Dict[str, Any]] = []
        for idx, ((avg_lat, avg_lon), items) in enumerate(ranked[:6], start=1):
            nearest_s = min(
                self.sensors_meta.values(),
                key=lambda s: haversine_km(avg_lat, avg_lon, float(s["lat"]), float(s["lng"])),
            )
            dist_to_s_m = round(
                haversine_km(avg_lat, avg_lon, float(nearest_s["lat"]), float(nearest_s["lng"])) * 1000.0,
                1,
            )
            oct14_16_cnt = sum(1 for x in items if x["report_date_bkk"] in oct14_16_days)
            dry_sensor_cnt = sum(1 for x in items if x["khwaeng_sensor_status_pm1h"] == "dry")
            hotspots.append({
                "hotspot_rank": idx,
                "recommended_sensor_lat": avg_lat,
                "recommended_sensor_lon": avg_lon,
                "flood_complaints_count": len(items),
                "complaints_during_oct14_16": oct14_16_cnt,
                "complaints_when_all_sensors_dry_pm1h": dry_sensor_cnt,
                "nearest_existing_sensor_code": nearest_s["code"],
                "nearest_existing_sensor_name": nearest_s["name"],
                "distance_to_nearest_sensor_m": dist_to_s_m,
            })

        pip_daily = [d["traffy_flood_reports_pip"] for d in oct14_16_daily]
        address_daily = [d["traffy_flood_reports_address"] for d in oct14_16_daily]
        case_wet_hours = sum(d["sensor_wet_hours"] for d in oct14_16_daily)
        pip_counts = " / ".join(map(str, pip_daily))
        case_description = (
            f"14–16 ต.ค. 2569 มีรายงานน้ำท่วม {pip_counts} เรื่องตามลำดับ รวม {sum(pip_daily)} เรื่อง "
            f"เซ็นเซอร์ในแขวงตรวจพบน้ำขังรวม {case_wet_hours} ชั่วโมง"
        )

        return {
            "question": (
                "Q2: เรื่องร้องเรียนน้ำท่วมใน Traffy Fondue ของแขวงอนุสาวรีย์ เกิดขึ้นตรงกับช่วงที่เซ็นเซอร์ถนนตรวจพบน้ำขังในสัดส่วนเท่าใด "
                "และเรื่องที่อยู่นอกรัศมีอ้างอิง 500 ม. กระจุกตัวบริเวณใด?"
            ),
            "total_flood_complaints_evaluated_pip": total_pip,
            "time_match_method": "ชั่วโมงที่แจ้งและช่องรายชั่วโมงก่อนหน้าและถัดไป",
            "public_grid_degrees": HOTSPOT_GRID_DEG,
            "spatial_join_vs_address_comparison": {
                **self.spatial_comparison,
                "note": (
                    "การจับพิกัดด้วย Point-in-Polygon กับขอบเขตแขวงอนุสาวรีย์ TH100502 "
                    f"เก็บเรื่องร้องเรียนน้ำท่วมในแขวงได้ {total_pip} เรื่อง (มี {total_pip - addr_total} เรื่อง "
                    "ที่ข้อความที่อยู่ไม่ได้ระบุคำว่า 'แขวงอนุสาวรีย์') กลุ่มที่มีชื่อแขวงในที่อยู่ "
                    "ในผลเปรียบเทียบเป็นกลุ่มย่อยของรายงานที่ผ่านการตรวจพิกัด"
                ),
            },
            "sensor_overlap_metrics": {
                "khwaeng_any_sensor_wet_pm1h": {
                    "matched_complaints": kh_wet_pm1h,
                    "total_complaints": total_pip,
                    "match_pct": round(kh_wet_pm1h / total_pip * 100.0, 2) if total_pip else 0.0,
                },
                "khwaeng_any_sensor_wet_exact_hour": {
                    "matched_complaints": kh_wet_exact,
                    "total_complaints": total_pip,
                    "match_pct": round(kh_wet_exact / total_pip * 100.0, 2) if total_pip else 0.0,
                },
                "nearest_sensor_wet_pm1h": {
                    "matched_complaints": nearest_wet_pm1h,
                    "total_complaints": total_pip,
                    "match_pct": round(nearest_wet_pm1h / total_pip * 100.0, 2) if total_pip else 0.0,
                },
                "nearest_sensor_wet_exact_hour": {
                    "matched_complaints": nearest_wet_exact,
                    "total_complaints": total_pip,
                    "match_pct": round(nearest_wet_exact / total_pip * 100.0, 2) if total_pip else 0.0,
                },
                "address_based_subset_pm1h": {
                    "matched_complaints": addr_kh_wet_pm1h,
                    "total_complaints": addr_total,
                    "match_pct": round(addr_kh_wet_pm1h / addr_total * 100.0, 2) if addr_total else 0.0,
                },
            },
            "distance_to_nearest_sensor_summary_m": {
                "stats_m": _quantile_summary(dists_m),
                "distance_step_m": PUBLIC_DISTANCE_STEP_M,
                "within_500m_count": len(within_500m),
                "within_500m_pct": round(len(within_500m) / total_pip * 100.0, 2) if total_pip else 0.0,
                "beyond_500m_count": len(beyond_500m),
                "beyond_500m_pct": round(len(beyond_500m) / total_pip * 100.0, 2) if total_pip else 0.0,
                "within_500m_wet_pm1h_pct": (
                    round(
                        sum(1 for r in within_500m if r["khwaeng_sensor_status_pm1h"] == "wet")
                        / len(within_500m)
                        * 100.0,
                        2,
                    )
                    if within_500m
                    else 0.0
                ),
                "beyond_500m_wet_pm1h_pct": (
                    round(
                        sum(1 for r in beyond_500m if r["khwaeng_sensor_status_pm1h"] == "wet")
                        / len(beyond_500m)
                        * 100.0,
                        2,
                    )
                    if beyond_500m
                    else 0.0
                ),
            },
            "case_study_oct14_16": {
                "description": case_description,
                "total_flood_reports_pip": sum(pip_daily),
                "total_flood_reports_address_subset": sum(address_daily),
                "sensor_wet_hours": case_wet_hours,
                "daily_breakdown": oct14_16_daily,
            },
            "recommended_sensor_hotspots_beyond_500m": hotspots,
            "key_findings": [
                f"จากรายงานน้ำท่วมในแขวง {total_pip} เรื่อง พบ {kh_wet_pm1h} เรื่องที่ตรงกับชั่วโมงน้ำขัง "
                f"ในชั่วโมงที่แจ้งหรือช่องข้างเคียง และตรงกับเซ็นเซอร์ใกล้สุด {nearest_wet_pm1h} เรื่อง",
                f"มี {len(beyond_500m)} เรื่อง ที่ห่างจากเซ็นเซอร์ในแขวงตัวที่ใกล้สุดเกิน 500 เมตร",
                case_description,
                "พิกัดแสดงตำแหน่งกึ่งกลางของกลุ่มรายงาน",
            ],
        }

    def generate_all_charts(self, out_dir: Path, q1: Dict[str, Any], q2: Dict[str, Any]) -> Dict[str, Path]:
        """Generate 4 publication-quality SVG charts in evidence/analysis/."""
        out_dir.mkdir(parents=True, exist_ok=True)
        charts = {
            "fig1_main_event_sep30_oct03": out_dir / "fig1_main_event_sep30_oct03.svg",
            "fig2_q1_rain_freeboard_vs_road_depth": out_dir / "fig2_q1_rain_freeboard_vs_road_depth.svg",
            "fig3_q2_daily_sensor_vs_traffy_oct": out_dir / "fig3_q2_daily_sensor_vs_traffy_oct.svg",
            "fig4_q2_sensor_coverage_hotspots_map": out_dir / "fig4_q2_sensor_coverage_hotspots_map.svg",
        }
        charts["fig1_main_event_sep30_oct03"].write_text(
            self._render_fig1_main_event(q1["main_event_sep30_oct03"]["daily_breakdown"]), encoding="utf-8"
        )
        charts["fig2_q1_rain_freeboard_vs_road_depth"].write_text(
            self._render_fig2_rain_freeboard_scatter(), encoding="utf-8"
        )
        charts["fig3_q2_daily_sensor_vs_traffy_oct"].write_text(
            self._render_fig3_oct_mismatch(q2["case_study_oct14_16"]), encoding="utf-8"
        )
        charts["fig4_q2_sensor_coverage_hotspots_map"].write_text(
            self._render_fig4_hotspot_map(q2["recommended_sensor_hotspots_beyond_500m"]),
            encoding="utf-8",
        )
        return charts

    def _render_fig1_main_event(self, daily_breakdown: List[Dict[str, Any]]) -> str:
        """Fig 1: 96-hour timeline (2026-09-30 00:00 to 2026-10-03 23:00) comparing
        Canal Freeboard (m), Hourly Rain r1h (mm), Road Max Depth (cm, ceiling >=20), and Traffy Flood Reports.
        """
        target_days = {"2026-09-30", "2026-10-01", "2026-10-02", "2026-10-03"}
        rows = [r for r in self.hourly if r["dt"] in target_days]
        n = len(rows)  # 96 hours
        W, H = 960, 620
        L, R = 120, 865

        def panel_title(top: float, bottom: float, label: str, color: str) -> str:
            # Rotated in the left margin so it never overlaps the tick labels
            cy = round((top + bottom) / 2, 2)
            return (f'<text x="{L - 44}" y="{cy}" text-anchor="middle" font-size="11" font-weight="bold" '
                    f'fill="{color}" transform="rotate(-90 {L - 44} {cy})">{label}</text>')

        def x_pos(i: int) -> float:
            return round(L + (R - L) * (i / max(n - 1, 1)), 2)

        svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" height="100%" font-family="sans-serif">',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            '<text x="480" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">'
            'เหตุการณ์ 30 ก.ย. – 3 ต.ค. 2569: ฝน ระดับคลอง น้ำบนถนน และรายงาน Traffy ในแขวงอนุสาวรีย์</text>',
            '<text x="480" y="48" text-anchor="middle" font-size="11" fill="#475569">'
            'ข้อมูล: สำนักการระบายน้ำ กทม. ผ่าน POPNIX Flood (flood.pop.in.th), สสน. (ThaiWater BKK021) และ Traffy Fondue</text>',
        ]

        # Day separators & labels
        for d_idx, (label, day) in enumerate(zip(
            ("30 ก.ย.", "1 ต.ค.", "2 ต.ค.", "3 ต.ค."), daily_breakdown
        )):
            x0 = x_pos(d_idx * 24)
            x1 = x_pos(min((d_idx + 1) * 24, n - 1))
            bg = "#fef2f2" if day["canal_overflow_hours"] else "#eff6ff"
            svg.append(f'<rect x="{x0}" y="65" width="{round(x1 - x0, 2)}" height="495" fill="{bg}" opacity="0.45"/>')
            svg.append(f'<line x1="{x0}" y1="65" x2="{x0}" y2="560" stroke="#cbd5e1" stroke-dasharray="4,4"/>')
            svg.append(
                f'<text x="{round((x0 + x1) / 2, 2)}" y="80" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">'
                f'{label} · ถนนเจอน้ำ {day["road_wet_hours"]} ชม.</text>'
            )

        # Panel 1: Rain r1h (mm) [y: 95..195, scale 0..8 mm]
        P1_T, P1_B = 95, 195
        svg.append(f'<rect x="{L}" y="{P1_T}" width="{R - L}" height="{P1_B - P1_T}" fill="none" stroke="#cbd5e1"/>')
        svg.append(panel_title(P1_T, P1_B, "ฝน r1h (มม.)", "#0284c7"))
        for val in (0, 2, 4, 6):
            yy = round(P1_B - (val / 7.0) * (P1_B - P1_T), 2)
            svg.append(f'<line x1="{L}" y1="{yy}" x2="{R}" y2="{yy}" stroke="#e2e8f0"/>')
            svg.append(f'<text x="{L - 6}" y="{yy + 4}" text-anchor="end" font-size="10" fill="#64748b">{val}</text>')
        bar_w = round((R - L) / max(n, 1) * 0.75, 2)
        for i, r in enumerate(rows):
            v = r.get("r1h_mm")
            if v is not None and v > 0:
                bh = min(v / 7.0, 1.0) * (P1_B - P1_T)
                bx = round(x_pos(i) - bar_w / 2, 2)
                by = round(P1_B - bh, 2)
                svg.append(f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{round(bh, 2)}" fill="#0284c7"/>')

        # Panel 2: Canal BKK021 Freeboard (m) [y: 220..335, scale -0.35..+0.45 m]
        P2_T, P2_B = 220, 335
        svg.append(f'<rect x="{L}" y="{P2_T}" width="{R - L}" height="{P2_B - P2_T}" fill="none" stroke="#cbd5e1"/>')
        svg.append(panel_title(P2_T, P2_B, "Freeboard (ม.)", "#dc2626"))

        def y_fb(fb: float) -> float:
            clamped = max(-0.35, min(0.45, fb))
            return round(P2_B - ((clamped - (-0.35)) / 0.80) * (P2_B - P2_T), 2)

        y_zero = y_fb(0.0)
        svg.append(f'<line x1="{L}" y1="{y_zero}" x2="{R}" y2="{y_zero}" stroke="#dc2626" stroke-width="1.5" stroke-dasharray="5,3"/>')
        svg.append(f'<text x="{R + 4}" y="{y_zero + 4}" font-size="10" font-weight="bold" fill="#dc2626">ตลิ่ง 0.0 ม.</text>')
        for val in (-0.2, 0.0, 0.2, 0.4):
            yy = y_fb(val)
            svg.append(f'<text x="{L - 6}" y="{yy + 4}" text-anchor="end" font-size="10" fill="#64748b">{val:+.1f}</text>')

        fb_pts = [
            f"{x_pos(i)},{y_fb(float(r['min_freeboard_m']))}"
            for i, r in enumerate(rows)
            if r.get("min_freeboard_m") is not None
        ]
        if fb_pts:
            svg.append(f'<polyline fill="none" stroke="#dc2626" stroke-width="2.2" points="{" ".join(fb_pts)}"/>')

        # Panel 3: Max Road Depth (cm, ceiling >= 20 cm) [y: 360..465, scale 0..22 cm]
        P3_T, P3_B = 360, 465
        svg.append(f'<rect x="{L}" y="{P3_T}" width="{R - L}" height="{P3_B - P3_T}" fill="none" stroke="#cbd5e1"/>')
        svg.append(panel_title(P3_T, P3_B, "น้ำบนถนน (ซม.)", "#7c3aed"))

        def y_depth(d: float) -> float:
            return round(P3_B - (min(max(d, 0.0), 22.0) / 22.0) * (P3_B - P3_T), 2)

        y_20 = y_depth(20.0)
        svg.append(f'<line x1="{L}" y1="{y_20}" x2="{R}" y2="{y_20}" stroke="#7c3aed" stroke-dasharray="3,3"/>')
        svg.append(f'<text x="{R + 4}" y="{y_20 + 4}" font-size="10" font-weight="bold" fill="#7c3aed">เพดาน ≥ 20 ซม.</text>')
        for val, lbl in ((0, "0"), (10, "10"), (20, "≥20")):
            yy = y_depth(val)
            svg.append(f'<text x="{L - 6}" y="{yy + 4}" text-anchor="end" font-size="10" fill="#64748b">{lbl}</text>')

        d_pts = [
            f"{x_pos(i)},{y_depth(float(r['max_road_depth_cm']))}"
            for i, r in enumerate(rows)
            if r.get("max_road_depth_cm") is not None
        ]
        if d_pts:
            svg.append(f'<polyline fill="none" stroke="#7c3aed" stroke-width="2.2" points="{" ".join(d_pts)}"/>')

        # Panel 4: Traffy Flood Reports per hour [y: 490..560, scale 0..8 reports]
        P4_T, P4_B = 490, 560
        svg.append(f'<rect x="{L}" y="{P4_T}" width="{R - L}" height="{P4_B - P4_T}" fill="none" stroke="#cbd5e1"/>')
        svg.append(panel_title(P4_T - 8, P4_B + 8, "รายงาน Traffy", "#ea580c"))
        for val in (0, 4, 8):
            yy = round(P4_B - (val / 8.0) * (P4_B - P4_T), 2)
            svg.append(f'<text x="{L - 6}" y="{yy + 4}" text-anchor="end" font-size="10" fill="#64748b">{val}</text>')
        for i, r in enumerate(rows):
            fl = r.get("flood_reports", 0)
            if fl > 0:
                bh = min(fl / 8.0, 1.0) * (P4_B - P4_T)
                bx = round(x_pos(i) - bar_w / 2, 2)
                by = round(P4_B - bh, 2)
                svg.append(f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{round(bh, 2)}" fill="#ea580c"/>')

        svg.append(
            '<text x="480" y="595" text-anchor="middle" font-size="11" fill="#334155">'
            'ค่า 20 ซม. คือเพดานเซ็นเซอร์ถนน อ่านเป็น ≥ 20 ซม. · พื้นสีแดงคือวันที่คลองแตะหรือสูงกว่าตลิ่ง</text>'
        )
        svg.append("</svg>")
        return "\n".join(svg)

    def _render_fig2_rain_freeboard_scatter(self) -> str:
        """Fig 2: Q1 Scatter plot of 3-hour rain (r3h_mm, X) vs Canal BKK021 Freeboard (min_freeboard_m, Y),
        colored by road standing water depth tier (Dry 0 cm, Slight 1-9 cm, Flooded 10-19 cm, Ceiling >= 20 cm).
        """
        W, H = 880, 540
        L, R, T, B = 90, 650, 75, 470
        MAX_X = 40.0  # r3h mm
        MIN_Y, MAX_Y = -0.35, 1.35  # freeboard m

        def px(r3h: float) -> float:
            return round(L + (min(max(r3h, 0.0), MAX_X) / MAX_X) * (R - L), 2)

        def py(fb: float) -> float:
            clamped = min(max(fb, MIN_Y), MAX_Y)
            return round(B - ((clamped - MIN_Y) / (MAX_Y - MIN_Y)) * (B - T), 2)

        svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" height="100%" font-family="sans-serif">',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            '<text x="440" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">'
            'Q1: ความสัมพันธ์ระหว่างปริมาณฝนสะสม 3 ชม. (r3h) และระยะพ้นตลิ่งคลองบางบัว (BKK021) ต่อระดับน้ำบนถนน</text>',
            '<text x="440" y="48" text-anchor="middle" font-size="11" fill="#475569">'
            'เฉพาะชั่วโมงที่มีค่าฝน ระดับคลอง และข้อมูลเซ็นเซอร์ถนนที่ใช้งานได้ โดยแยกข้อมูลอุโมงค์ TN.BKA.01 ออก</text>',
            f'<rect x="{L}" y="{T}" width="{R - L}" height="{B - T}" fill="#f8fafc" stroke="#cbd5e1"/>',
        ]

        # Overflow zone shading (freeboard <= 0)
        y_zero = py(0.0)
        svg.append(
            f'<rect x="{L}" y="{y_zero}" width="{R - L}" height="{round(B - y_zero, 2)}" fill="#fee2e2" opacity="0.45"/>'
        )
        svg.append(
            f'<line x1="{L}" y1="{y_zero}" x2="{R}" y2="{y_zero}" stroke="#dc2626" stroke-width="1.5" stroke-dasharray="6,4"/>'
        )
        svg.append(f'<text x="{R - 8}" y="{y_zero - 6}" text-anchor="end" font-size="11" font-weight="bold" fill="#dc2626">ระดับตลิ่งคลองบางบัว (Freeboard = 0.0 ม.)</text>')

        # Axes grid
        for xv in (0, 5, 10, 15, 20, 30, 40):
            xx = px(xv)
            svg.append(f'<line x1="{xx}" y1="{T}" x2="{xx}" y2="{B}" stroke="#e2e8f0"/>')
            svg.append(f'<text x="{xx}" y="{B + 18}" text-anchor="middle" font-size="11" fill="#475569">{xv}</text>')
        for yv in (-0.2, 0.0, 0.2, 0.5, 0.8, 1.1):
            yy = py(yv)
            svg.append(f'<line x1="{L}" y1="{yy}" x2="{R}" y2="{yy}" stroke="#e2e8f0"/>')
            svg.append(f'<text x="{L - 8}" y="{yy + 4}" text-anchor="end" font-size="11" fill="#475569">{yv:+.1f} ม.</text>')

        svg.append(f'<text x="{round((L + R) / 2, 2)}" y="{B + 42}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">ปริมาณฝนสะสม 3 ชั่วโมง r3h (มม.)</text>')
        svg.append(f'<text x="24" y="{round((T + B) / 2, 2)}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b" transform="rotate(-90 24 {round((T + B) / 2, 2)})">ระยะพ้นตลิ่งคลอง BKK021 Freeboard (ม.)</text>')

        # Plot points in order: dry first, then slight, then 10-19cm, then >=20cm on top
        pts_by_tier: Dict[int, List[Tuple[float, float]]] = {0: [], 1: [], 2: [], 3: []}
        for r in self.hourly:
            r3 = r.get("r3h_mm")
            fb = r.get("min_freeboard_m")
            rd = r.get("max_road_depth_cm")
            if r3 is None or fb is None or rd is None:
                continue
            # Filter dry hours with 0 rain lightly to keep SVG compact while showing all wet/rain points
            if rd < 1.0:
                pts_by_tier[0].append((float(r3), float(fb)))
            elif rd < 10.0:
                pts_by_tier[1].append((float(r3), float(fb)))
            elif rd < POPNIX_DEPTH_CEILING_CM:
                pts_by_tier[2].append((float(r3), float(fb)))
            else:
                pts_by_tier[3].append((float(r3), float(fb)))

        styles = {
            0: ("#94a3b8", 2.8, 0.35, "ถนนแห้ง (0 ซม.)"),
            1: ("#f59e0b", 4.5, 0.85, "น้ำขังเล็กน้อย (1–9 ซม.)"),
            2: ("#ea580c", 5.5, 0.90, "น้ำท่วมถนน (10–19 ซม.)"),
            3: ("#7c3aed", 6.5, 0.95, "แตะเพดานเซ็นเซอร์ (≥ 20 ซม.)"),
        }

        for tier_idx in (0, 1, 2, 3):
            color, rad, op, _lbl = styles[tier_idx]
            seen_coords = set()
            for r3_v, fb_v in pts_by_tier[tier_idx]:
                cx, cy = px(r3_v), py(fb_v)
                if tier_idx == 0 and (cx, cy) in seen_coords:
                    continue
                seen_coords.add((cx, cy))
                svg.append(f'<circle cx="{cx}" cy="{cy}" r="{rad}" fill="{color}" fill-opacity="{op}" stroke="#ffffff" stroke-width="0.5"/>')

        # Legend
        LX, LY = 670, 95
        svg.append(f'<rect x="{LX}" y="{LY}" width="195" height="175" rx="6" fill="#f8fafc" stroke="#cbd5e1"/>')
        svg.append(f'<text x="{LX + 12}" y="{LY + 24}" font-size="12" font-weight="bold" fill="#0f172a">ระดับน้ำสูงสุดบนถนน</text>')
        for idx, (color, rad, _op, lbl) in styles.items():
            yy = LY + 50 + idx * 30
            cnt = len(pts_by_tier[idx])
            svg.append(f'<circle cx="{LX + 22}" cy="{yy - 4}" r="{rad}" fill="{color}"/>')
            svg.append(f'<text x="{LX + 36}" y="{yy}" font-size="11" fill="#334155">{lbl} ({cnt} ชม.)</text>')

        svg.append("</svg>")
        return "\n".join(svg)

    def _render_fig3_oct_mismatch(self, case_study: Dict[str, Any]) -> str:
        """Fig 3: Daily comparison across 2026-09-29 to 2026-10-31 of
        Sensor Wet Hours vs Traffy Flood Reports in Khwaeng Anusawari, highlighting Oct 14-16.
        """
        daily: Dict[str, Dict[str, int]] = defaultdict(lambda: {"wet_hours": 0, "flood_reports": 0})
        for r in self.hourly:
            if r["dt"] <= "2026-10-31":
                daily[r["dt"]]["wet_hours"] += r["sensors_wet_count"] > 0
        for report in self.coverage:
            if report["report_date_bkk"] <= "2026-10-31":
                daily[report["report_date_bkk"]]["flood_reports"] += 1

        days = sorted(daily.keys())
        n = len(days)
        W, H = 940, 480
        L, R, T, B = 75, 880, 75, 395

        svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" height="100%" font-family="sans-serif">',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            '<text x="470" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">'
            'Q2: จำนวนชั่วโมงที่เซ็นเซอร์ถนนเจอน้ำ vs จำนวนเรื่องร้องเรียนน้ำท่วม Traffy รายวัน (29 ก.ย. – 31 ต.ค. 2569)</text>',
            '<text x="470" y="48" text-anchor="middle" font-size="11" fill="#475569">'
            f'{escape(case_study["description"])}</text>',
            f'<rect x="{L}" y="{T}" width="{R - L}" height="{B - T}" fill="#f8fafc" stroke="#cbd5e1"/>',
        ]

        highest = max((max(day.values()) for day in daily.values()), default=0)
        max_val = (highest // 10 + 1) * 10
        for v in range(0, max_val, 10):
            yy = round(B - (v / max_val) * (B - T), 2)
            svg.append(f'<line x1="{L}" y1="{yy}" x2="{R}" y2="{yy}" stroke="#e2e8f0"/>')
            svg.append(f'<text x="{L - 8}" y="{yy + 4}" text-anchor="end" font-size="10" fill="#475569">{v}</text>')

        slot_w = (R - L) / max(n, 1)
        bar_w = round(slot_w * 0.38, 2)

        # Highlight Oct 14-16 box
        oct14_idx = days.index("2026-10-14") if "2026-10-14" in days else -1
        if oct14_idx >= 0:
            hx = round(L + oct14_idx * slot_w - 2, 2)
            hw = round(slot_w * 3 + 4, 2)
            svg.append(f'<rect x="{hx}" y="{T}" width="{hw}" height="{B - T}" fill="#fef3c7" stroke="#f59e0b" stroke-dasharray="4,3"/>')
            svg.append(
                f'<text x="{round(hx + hw / 2, 2)}" y="{T + 18}" text-anchor="middle" font-size="11" font-weight="bold" fill="#b45309">'
                '14–16 ต.ค.</text>'
            )

        for i, d_str in enumerate(days):
            cx = L + (i + 0.5) * slot_w
            wh = daily[d_str]["wet_hours"]
            fl = daily[d_str]["flood_reports"]

            if wh > 0:
                h1 = (wh / max_val) * (B - T)
                svg.append(
                    f'<rect x="{round(cx - bar_w, 2)}" y="{round(B - h1, 2)}" width="{bar_w}" height="{round(h1, 2)}" fill="#2563eb"/>'
                )
            if fl > 0:
                h2 = (fl / max_val) * (B - T)
                svg.append(
                    f'<rect x="{round(cx, 2)}" y="{round(B - h2, 2)}" width="{bar_w}" height="{round(h2, 2)}" fill="#ea580c"/>'
                )
            if i % 2 == 0:
                lbl = d_str[5:]
                svg.append(
                    f'<text x="{round(cx, 2)}" y="{B + 16}" text-anchor="middle" font-size="9" fill="#334155" transform="rotate(35 {round(cx, 2)} {B + 16})">{lbl}</text>'
                )

        # Legend
        svg.append('<rect x="610" y="85" width="255" height="52" rx="5" fill="#ffffff" stroke="#cbd5e1"/>')
        svg.append('<rect x="622" y="96" width="14" height="12" fill="#2563eb"/>')
        svg.append('<text x="642" y="106" font-size="11" fill="#1e293b">จำนวนชั่วโมงที่เซ็นเซอร์ถนนเจอน้ำ (ชม./วัน)</text>')
        svg.append('<rect x="622" y="116" width="14" height="12" fill="#ea580c"/>')
        svg.append('<text x="642" y="126" font-size="11" fill="#1e293b">จำนวนเรื่องร้องเรียนน้ำท่วม Traffy (เรื่อง/วัน)</text>')

        svg.append("</svg>")
        return "\n".join(svg)

    def _render_fig4_hotspot_map(self, hotspots: List[Dict[str, Any]]) -> str:
        """Map study sensors, reference radii, and grouped complaint locations."""
        W, H = 880, 580
        L, R, T, B = 70, 590, 75, 520

        # Load the Anusawari polygon first so the map extent always contains it
        polys: List[Any] = []
        boundaries_csv = Path(__file__).resolve().parent.parent.parent / "reference" / "khwaeng_boundaries.csv"
        if boundaries_csv.exists():
            with open(boundaries_csv, "r", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    if row.get("name_th") == STUDY_KHWAENG:
                        polys.extend(parse_wkt_polygons(row["wkt"]))
        lons = [lon for poly in polys for lon, _ in poly[0]] or [100.582, 100.635]
        lats = [lat for poly in polys for _, lat in poly[0]] or [13.848, 13.896]
        lon_c, lat_c = (min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2
        kx = math.cos(math.radians(lat_c))  # metres per degree of lon shrink by cos(lat)
        pad = 18
        span_x = (max(lons) - min(lons)) * kx
        span_y = max(lats) - min(lats)
        scale = min((R - L - 2 * pad) / span_x, (B - T - 2 * pad) / span_y)  # px per degree of lat
        cx_px, cy_px = (L + R) / 2, (T + B) / 2

        def mx(lon: float) -> float:
            return round(cx_px + (lon - lon_c) * kx * scale, 2)

        def my(lat: float) -> float:
            return round(cy_px - (lat - lat_c) * scale, 2)

        # 500 m radius in pixels (1 degree of latitude is about 111 km)
        r_500m_px = round((0.5 / 111.0) * scale, 1)

        svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" height="100%" font-family="sans-serif">',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            '<text x="440" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">'
            'Q2: เซ็นเซอร์ถนนและกลุ่มรายงานน้ำท่วมที่อยู่ไกลจากเซ็นเซอร์ในแขวงอนุสาวรีย์</text>',
            '<text x="440" y="48" text-anchor="middle" font-size="11" fill="#475569">'
            'วงสีเขียวแสดงรัศมีอ้างอิง 500 ม. · จุดสีแดงแสดงกึ่งกลางกลุ่มรายงานที่อยู่นอกรัศมี</text>',
            f'<rect x="{L}" y="{T}" width="{R - L}" height="{B - T}" fill="#f8fafc" stroke="#cbd5e1"/>',
        ]

        # Draw Anusawari polygon
        for poly in polys:
            pts_str = " ".join(f"{mx(lon)},{my(lat)}" for lon, lat in poly[0])
            svg.append(f'<polygon points="{pts_str}" fill="#f1f5f9" stroke="#475569" stroke-width="1.8"/>')

        # 500 m reference radii
        for _, s in sorted(self.sensors_meta.items()):
            sx, sy = mx(float(s["lng"])), my(float(s["lat"]))
            svg.append(
                f'<circle cx="{sx}" cy="{sy}" r="{r_500m_px}" fill="#22c55e" fill-opacity="0.14" stroke="#16a34a" stroke-dasharray="3,3"/>'
            )

        # Existing sensors
        for code, s in sorted(self.sensors_meta.items()):
            sx, sy = mx(float(s["lng"])), my(float(s["lat"]))
            svg.append(f'<rect x="{round(sx - 5, 2)}" y="{round(sy - 5, 2)}" width="10" height="10" fill="#15803d" stroke="#ffffff" stroke-width="1.5"/>')
            svg.append(f'<text x="{round(sx + 8, 2)}" y="{round(sy + 4, 2)}" font-size="9.5" font-weight="bold" fill="#14532d">{code}</text>')

        # Top 4 recommended hotspots (> 500m)
        for hs in hotspots[:4]:
            hx, hy = mx(hs["recommended_sensor_lon"]), my(hs["recommended_sensor_lat"])
            svg.append(
                f'<circle cx="{hx}" cy="{hy}" r="9" fill="#dc2626" fill-opacity="0.25" stroke="#dc2626" stroke-width="2"/>'
            )
            svg.append(f'<circle cx="{hx}" cy="{hy}" r="4" fill="#dc2626"/>')
            svg.append(
                f'<text x="{round(hx + 11, 2)}" y="{round(hy + 4, 2)}" font-size="10.5" font-weight="bold" fill="#b91c1c">'
                f'กลุ่ม #{hs["hotspot_rank"]} ({hs["flood_complaints_count"]} เรื่อง)</text>'
            )

        # Side panel summary
        PX, PY = 605, 75
        svg.append(f'<rect x="{PX}" y="{PY}" width="260" height="445" rx="6" fill="#f8fafc" stroke="#cbd5e1"/>')
        svg.append(f'<text x="{PX + 14}" y="{PY + 24}" font-size="13" font-weight="bold" fill="#0f172a">สรุปการครอบคลุมในแขวงอนุสาวรีย์</text>')
        svg.append(f'<rect x="{PX + 14}" y="{PY + 42}" width="10" height="10" fill="#15803d"/>')
        svg.append(f'<text x="{PX + 30}" y="{PY + 51}" font-size="11" fill="#334155">เซ็นเซอร์ {len(self.sensors_meta)} จุด (ถนน 6, อุโมงค์ 1)</text>')
        svg.append(f'<circle cx="{PX + 19}" cy="{PY + 68}" r="5" fill="#dc2626"/>')
        svg.append(f'<text x="{PX + 30}" y="{PY + 72}" font-size="11" fill="#b91c1c">พิกัดกึ่งกลางกลุ่มรายงาน</text>')

        svg.append(f'<text x="{PX + 14}" y="{PY + 110}" font-size="12" font-weight="bold" fill="#0f172a">กลุ่มที่พบมากที่สุด (&gt; 500 ม.)</text>')
        for i, hs in enumerate(hotspots[:4]):
            yy = PY + 135 + i * 66
            svg.append(
                f'<text x="{PX + 14}" y="{yy}" font-size="11" font-weight="bold" fill="#b91c1c">'
                f'#{hs["hotspot_rank"]}: ({hs["recommended_sensor_lat"]}, {hs["recommended_sensor_lon"]})</text>'
            )
            svg.append(
                f'<text x="{PX + 14}" y="{yy + 16}" font-size="10" fill="#475569">'
                f'ร้องเรียน {hs["flood_complaints_count"]} เรื่อง | ห่าง {hs["nearest_existing_sensor_code"]} {hs["distance_to_nearest_sensor_m"]} ม.</text>'
            )

        svg.append("</svg>")
        return "\n".join(svg)
