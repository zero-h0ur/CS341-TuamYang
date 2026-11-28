"""End-to-End Runner for Issue #24 (Curated Tables) and Issue #25 (Q1 & Q2 Analysis + Charts).

Usage:
    python -X utf8 scripts/run_anusawari_curated.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.curated.anusawari_analyzer import AnusawariAnalyzer  # noqa: E402
from src.curated.anusawari_builder import AnusawariCuratedBuilder  # noqa: E402


def main() -> int:
    print("=== Building Issue #24 Curated Tables for Khwaeng Anusawari ===")
    builder = AnusawariCuratedBuilder(base_dir=ROOT)
    built = builder.build_all()
    saved_tables = builder.save_tables(built)

    hourly = built["anusawari_hourly"]
    events = built["flood_events"]
    coverage = built["traffy_sensor_coverage"]
    spatial_comp = built["spatial_comparison"]

    print(f"  - anusawari_hourly:       {len(hourly):,} rows -> {saved_tables['anusawari_hourly']}")
    print(f"  - flood_events:           {len(events):,} rows -> {saved_tables['flood_events']}")
    print(f"  - traffy_sensor_coverage: {len(coverage):,} rows -> {saved_tables['traffy_sensor_coverage']}")

    print("\n=== Running Issue #25 Analysis (Q1 & Q2) and Generating Charts ===")
    analyzer = AnusawariAnalyzer(
        anusawari_hourly=hourly,
        flood_events=events,
        traffy_sensor_coverage=coverage,
        sensors_meta=builder.anusawari_sensors,
        spatial_comparison=spatial_comp,
    )
    q1 = analyzer.analyze_q1()
    q2 = analyzer.analyze_q2()

    out_dir = ROOT / "evidence" / "analysis"
    out_dir.mkdir(parents=True, exist_ok=True)

    (out_dir / "q1_anusawari_analysis.json").write_text(
        json.dumps(q1, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "q2_anusawari_analysis.json").write_text(
        json.dumps(q2, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Save hotspots CSV for quick reference in report
    hotspots = q2["recommended_sensor_hotspots_beyond_500m"]
    if hotspots:
        with open(out_dir / "q2_recommended_hotspots.csv", "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(hotspots[0].keys()))
            writer.writeheader()
            writer.writerows(hotspots)

    # Save sample JSONL files in evidence/analysis/
    for name in ("anusawari_hourly", "flood_events", "traffy_sensor_coverage"):
        rows = built[name]
        sample_path = out_dir / f"{name}.sample.jsonl"
        sample_path.write_text(
            "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows[:10]),
            encoding="utf-8",
        )

    charts = analyzer.generate_all_charts(out_dir, q1, q2)
    for c_name, c_path in charts.items():
        print(f"  - Generated chart {c_name}: {c_path}")

    # Write comprehensive Markdown summary for the report
    md = _build_markdown_summary(hourly, events, coverage, q1, q2)
    summary_path = out_dir / "analysis_summary.md"
    summary_path.write_text(md, encoding="utf-8")
    print(f"  - Saved summary report: {summary_path}")
    print("=== Issue #24 and Issue #25 Pipeline Completed Successfully ===")
    return 0


def _build_markdown_summary(hourly, events, coverage, q1, q2) -> str:
    ev_sum = q1["flood_events_summary"]
    dur_stats = ev_sum["uncensored_duration_hours_stats"]
    main_ev = q1["main_event_sep30_oct03"]["daily_breakdown"]
    ov = q2["sensor_overlap_metrics"]
    dist_sum = q2["distance_to_nearest_sensor_summary_m"]
    oct_days = q2["case_study_oct14_16"]["daily_breakdown"]
    hotspots = q2["recommended_sensor_hotspots_beyond_500m"]

    lines = [
        "# ผลการสร้างตาราง Curated (#24) และการวิเคราะห์ Q1–Q2 (#25): พื้นที่ศึกษาแขวงอนุสาวรีย์ เขตบางเขน",
        "",
        "> **ผู้รับผิดชอบ:** `@nustapark6709650334` (Issue #24, Issue #25 Q1) และ `@ronnakrit303` (Issue #25 Q2)  ",
        "> **ช่วงเวลาข้อมูล:** `2026-09-29 15:00` ถึง `2026-11-28 23:00` (เวลาไทย UTC+7, รวม **1,449 ชั่วโมง**)  ",
        "> **แหล่งข้อมูลและเครดิต (Attribution):** ข้อมูลระดับน้ำบนถนนและน้ำฝนรายชั่วโมงจาก สำนักการระบายน้ำ กรุงเทพมหานคร ผ่าน POPNIX Flood (`flood.pop.in.th`) ร่วมกับข้อมูลระดับน้ำคลองบางบัว (`BKK021`) และข้อมูลฝนบางสถานีจาก สถาบันสารสนเทศทรัพยากรน้ำ (สสน. / ThaiWater) และเรื่องร้องเรียนจาก Traffy Fondue",
        "",
        "---",
        "",
        "## 1. สรุปตาราง Curated พื้นที่ศึกษาแขวงอนุสาวรีย์ (Issue #24)",
        "",
        "| ชื่อตาราง | จำนวนแถว | หน่วยของตาราง (Grain) | ข้อตกลงคุณภาพข้อมูลที่บังคับใช้ |",
        "| :--- | :---: | :--- | :--- |",
        f"| `data/curated/anusawari_hourly` | **{len(hourly):,}** | 1 แถว = 1 ชั่วโมง (`2026-09-29 15:00` – `2026-11-28 23:00`) | รวมชั่วโมงที่ไม่มีเหตุการณ์, `null != 0`, `sensors_usable` = 6 ก่อน 29 ต.ค. และ 7 หลัง `TN.BKA.01` เริ่มส่งค่า, เพดานความลึก `≥ 20 ซม.` (`depth_censored = true`), ไม่หาค่าเฉลี่ยความลึก |",
        f"| `data/curated/flood_events` | **{len(events):,}** | 1 แถว = 1 เหตุการณ์น้ำขัง (ห่างกันเกิน 3 ชม. นับเป็นคนละครั้ง) | เหตุการณ์ที่ 1 (`2026-09-29 15:00` – `2026-10-02 18:00`) ติดธง `start_censored = true` เพราะ POPNIX เริ่มบันทึกขณะมีน้ำขังอยู่แล้ว |",
        f"| `data/curated/traffy_sensor_coverage` | **{len(coverage):,}** | 1 แถว = 1 เรื่องร้องเรียนน้ำท่วมในแขวงอนุสาวรีย์ (Point-in-Polygon) | ตัดข้อความร้องเรียน ที่อยู่ และข้อมูลส่วนบุคคลออกทั้งหมด, คำนวณระยะถึง sensor ที่ใกล้สุดและสถานะ sensor (`wet`/`dry`/`no_data`) ณ ชั่วโมงแจ้งและ `±1 ชม.` |",
        "",
        "---",
        "",
        "## 2. ผลการวิเคราะห์ Q1: ปริมาณฝน + ระดับน้ำคลองบางบัว (`BKK021`) $\\rightarrow$ น้ำขังบนถนนและระยะเวลาน้ำขัง",
        "",
        "### 2.1 เหตุการณ์หลัก `30 ก.ย. – 3 ต.ค. 2569` (คลองล้นตลิ่ง vs น้ำท่วมจากฝน)",
        "| วันที่ | Freeboard คลอง BKK021 ต่ำสุด (ม.) | ชม. ที่คลองล้นตลิ่ง | ฝนสะสมรายวัน `r1h` (มม.) | Peak `r1h` / `r3h` (มม.) | ชม. ที่ถนนเจอน้ำ (`>= 1 ซม.`) | ชม. ที่ถนนท่วม (`>= 10 ซม.`) | ความลึกสูงสุดบนถนน | เรื่องน้ำท่วม Traffy (เรื่อง) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for d in main_ev:
        lines.append(
            f"| **{d['dt']}** | `{d['min_freeboard_m']:+.3f}` | {d['canal_overflow_hours']} ชม. | {d['rain_daily_sum_r1h_mm']} | {d['peak_r1h_mm']} / {d['peak_r3h_mm']} | **{d['road_wet_hours']} ชม.** ({d['wet_window_hours']}) | {d['road_wet_10cm_hours']} ชม. | **{d['max_road_depth_display']}** | {d['traffy_flood_reports']} |"
        )

    lines.extend([
        "",
        "### 2.2 เปรียบเทียบชั่วโมงที่มีฝนตก: ถนนแห้ง vs ถนนมีน้ำขัง (แยกอุโมงค์ `TN.BKA.01` ออก)",
        "| กลุ่มชั่วโมงที่มีฝนตก (`r1h > 0` หรือ `r3h > 0`) | จำนวนชั่วโมง | `r1h` ค่ากลาง / สูงสุด (มม.) | `r3h` ค่ากลาง / สูงสุด (มม.) | Freeboard คลองค่ากลาง (ม.) | ชม. ที่คลองล้นตลิ่ง |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    rg = q1["rain_hours_comparison_by_road_depth"]
    for label, key in [
        ("ฝนตกแต่ถนนแห้ง (`0 ซม.`)", "rain_but_road_dry_0cm"),
        ("ฝนตกและน้ำขังเล็กน้อย (`1–9 ซม.`)", "rain_and_road_slight_1_to_9cm"),
        ("ฝนตกและน้ำท่วมถนน (`10–19 ซม.`)", "rain_and_road_flooded_10_to_19cm"),
        ("ฝนตกและน้ำแตะเพดาน (`≥ 20 ซม.`)", "rain_and_road_at_ceiling_ge_20cm"),
        ("รวมฝนตกและน้ำท่วมถนน (`>= 10 ซม.`)", "rain_and_road_ge_10cm_combined"),
    ]:
        g = rg[key]
        lines.append(
            f"| {label} | {g['hours_count']} | {g['r1h_mm']['median']} / {g['r1h_mm']['max']} | {g['r3h_mm']['median']} / {g['r3h_mm']['max']} | `{g['canal_freeboard_m']['median']}` | {g['canal_overflow_hours']} |"
        )

    lines.extend([
        "",
        "### 2.3 สรุประยะเวลาน้ำขังจาก `flood_events` (ตัด `start_censored = true` ออกตามข้อตกลง)",
        f"- **จำนวนเหตุการณ์น้ำขังทั้งหมด:** **{ev_sum['total_events_detected']} ครั้ง**",
        f"- **เหตุการณ์ที่ตัดออกจากการหาค่าสถิติระยะเวลา (`start_censored = true`):** 1 ครั้ง คือ **Event #1 (`2026-09-29 15:00` – `2026-10-02 18:00`)** กินเวลาที่สังเกตได้ 76 ชม. (เจอน้ำ 74 ชม., ความลึกสูงสุด `≥ 20 ซม.`, freeboard ต่ำสุด `-0.295 ม.`) เนื่องจาก POPNIX เริ่มบันทึกขณะน้ำท่วมขังอยู่แล้ว",
        f"- **สถิติระยะเวลาน้ำขังของเหตุการณ์ที่ทราบเวลาเริ่มจริง ({ev_sum['uncensored_events_count']} ครั้ง):**",
        f"  - ระยะเวลารวม (`duration_hours`): ต่ำสุด **{dur_stats['min']} ชม.**, ค่ากลาง (Median) **{dur_stats['median']} ชม.** (IQR: `{dur_stats['p25']}–{dur_stats['p75']} ชม.`), สูงสุด **{dur_stats['max']} ชม.** (เหตุการณ์วันที่ 3 ต.ค. `11:00–22:00 น.`)",
        f"  - เหตุการณ์ที่ความลึกตั้งแต่ `10 ซม.` ขึ้นไป: **{ev_sum['uncensored_events_reaching_10cm_count']} ครั้ง** (และแตะเพดาน `≥ 20 ซม.` จำนวน **{ev_sum['uncensored_events_reaching_ceiling_20cm_count']} ครั้ง**)",
        "",
        "---",
        "",
        "## 3. ผลการวิเคราะห์ Q2: สัดส่วนเรื่องร้องเรียนน้ำท่วม Traffy ที่ตรงกับเซ็นเซอร์ และจุดบอด (`> 500 ม.`)",
        "",
        "### 3.1 สัดส่วนเรื่องน้ำท่วมที่เกิดตอนเซ็นเซอร์เจอน้ำ (`±1 ชั่วโมง` และชั่วโมงเดียวกัน)",
        "| วิธีคัดกรองเรื่องน้ำท่วมในแขวงอนุสาวรีย์ | จำนวนเรื่องน้ำท่วมทั้งหมด | ตรงกับเวลาที่เซ็นเซอร์ในแขวงเจอน้ำ (`±1 ชม.`) | ตรงกับเวลาที่เซ็นเซอร์ในแขวงเจอน้ำ (ชม. เดียวกัน) | ตรงกับเซ็นเซอร์ตัวที่ใกล้จุดแจ้งที่สุด (`±1 ชม.`) |",
        "| :--- | :---: | :---: | :---: | :---: |",
        f"| **พิกัด Point-in-Polygon (`TH100502`)** | **{q2['total_flood_complaints_evaluated_pip']} เรื่อง** | **{ov['khwaeng_any_sensor_wet_pm1h']['matched_complaints']} เรื่อง ({ov['khwaeng_any_sensor_wet_pm1h']['match_pct']}%)** | {ov['khwaeng_any_sensor_wet_exact_hour']['matched_complaints']} เรื่อง ({ov['khwaeng_any_sensor_wet_exact_hour']['match_pct']}%) | {ov['nearest_sensor_wet_pm1h']['matched_complaints']} เรื่อง ({ov['nearest_sensor_wet_pm1h']['match_pct']}%) |",
        f"| **เฉพาะที่มีคำว่า 'แขวงอนุสาวรีย์' ในที่อยู่** | **{ov['address_based_subset_pm1h']['total_complaints']} เรื่อง** | **{ov['address_based_subset_pm1h']['matched_complaints']} เรื่อง ({ov['address_based_subset_pm1h']['match_pct']}%)** | - | - |",
        "| *ผลสแกนเบื้องต้น (`scan_popnix_districts.py`)* | *527 เรื่อง* | *128 เรื่อง (24.29%)* | - | - |",
        "",
        "### 3.2 กรณีศึกษา `14–16 ต.ค. 2569`: คนแจ้งน้ำท่วม 44–51 เรื่อง/วัน แต่เซ็นเซอร์เจอน้ำแค่ 2 ชม.",
        "| วันที่ | เรื่องน้ำท่วม Traffy (Point-in-Polygon) | เรื่องน้ำท่วม Traffy (ตามชื่อในที่อยู่) | ชม. ที่เซ็นเซอร์ถนนเจอน้ำ | ความลึกสูงสุดที่เซ็นเซอร์วัดได้ | เรื่องที่ห่างเซ็นเซอร์ `> 500 ม.` | ระยะห่างเซ็นเซอร์ค่ากลาง (ม.) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for d in oct_days:
        lines.append(
            f"| **{d['dt']}** | **{d['traffy_flood_reports_pip']} เรื่อง** | {d['traffy_flood_reports_address']} เรื่อง | **{d['sensor_wet_hours']} ชม.** | {d['max_depth_display'] or '0 ซม.'} | {d['reports_beyond_500m']} เรื่อง | {d['median_dist_to_sensor_m']} ม. |"
        )

    lines.extend([
        "",
        f"### 3.3 จุดกระจุกตัวของเรื่องร้องเรียนที่ห่างเซ็นเซอร์เกิน 500 เมตร ({dist_sum['beyond_500m_count']} / {q2['total_flood_complaints_evaluated_pip']} เรื่อง = {dist_sum['beyond_500m_pct']}%)",
        "| อันดับ | พิกัดแนะนำ `(lat, lon)` | บริเวณ / แนวถนน-ซอย | จำนวนเรื่องน้ำท่วม | เรื่องในช่วง `14–16 ต.ค.` | เซ็นเซอร์ปัจจุบันที่ใกล้สุด | ระยะห่าง (ม.) |",
        "| :---: | :---: | :--- | :---: | :---: | :---: | :---: |",
    ])
    for hs in hotspots:
        lines.append(
            f"| **#{hs['hotspot_rank']}** | `({hs['recommended_sensor_lat']}, {hs['recommended_sensor_lon']})` | {hs['area_label_th']} | **{hs['flood_complaints_count']} เรื่อง** | {hs['complaints_during_oct14_16']} เรื่อง | `{hs['nearest_existing_sensor_code']}` | {hs['distance_to_nearest_sensor_m']} ม. |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 4. กราฟประกอบใน `evidence/analysis/`",
        "1. [`fig1_main_event_sep30_oct03.svg`](./fig1_main_event_sep30_oct03.svg) — เหตุการณ์หลัก `30 ก.ย. – 3 ต.ค. 2569` (ฝน `r1h`, Freeboard คลองบางบัว, ความลึกน้ำบนถนนเพดาน `≥ 20 ซม.`, และยอดแจ้ง Traffy รายชั่วโมง)",
        "2. [`fig2_q1_rain_freeboard_vs_road_depth.svg`](./fig2_q1_rain_freeboard_vs_road_depth.svg) — ความสัมพันธ์ระหว่างฝนสะสม `r3h` กับ Freeboard คลองบางบัว แยกตามระดับน้ำขังบนถนน",
        "3. [`fig3_q2_daily_sensor_vs_traffy_oct.svg`](./fig3_q2_daily_sensor_vs_traffy_oct.svg) — เปรียบเทียบชั่วโมงน้ำขังจากเซ็นเซอร์กับเรื่องร้องเรียนน้ำท่วม Traffy รายวัน ชี้เป้ากรณีศึกษา `14–16 ต.ค.`",
        "4. [`fig4_q2_sensor_coverage_hotspots_map.svg`](./fig4_q2_sensor_coverage_hotspots_map.svg) — แผนที่ขอบเขตแขวงอนุสาวรีย์ รัศมี 500 ม. รอบเซ็นเซอร์ทั้ง 7 จุด จุดแจ้ง Traffy และพิกัดแนะนำติดตั้งเซ็นเซอร์เพิ่ม",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
