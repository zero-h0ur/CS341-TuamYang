"""End-to-End Runner for Issue #24 (Curated Tables) and Issue #25 (Q1 & Q2 Analysis + Charts).

Usage:
    python -X utf8 scripts/run_anusawari_curated.py --source snapshot
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.curated.anusawari_analyzer import AnusawariAnalyzer  # noqa: E402
from src.curated.anusawari_builder import (  # noqa: E402
    AnusawariCuratedBuilder,
    DEFAULT_END_TS_BKK,
)

BKK = timezone(timedelta(hours=7))
LIVE_DIR = ROOT / "data" / "curated_live"


def live_start_ts_bkk() -> str:
    """First hour after the fixed study window (the window used in the report)."""
    end = datetime.strptime(DEFAULT_END_TS_BKK, "%Y-%m-%d %H:%M")
    return (end + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")


def run_live(end_arg: str | None) -> int:
    """Build hours after the study window into data/curated_live/ for the web monthly view.

    The study snapshot in data/curated/ and the Q1/Q2 evidence in evidence/analysis/ are not touched,
    so the numbers in the report stay reproducible.
    """
    builder = AnusawariCuratedBuilder(base_dir=ROOT, output_dir=LIVE_DIR)
    has_trusted_popnix = (builder.trusted_dir / "popnix_roads").exists() and any(
        (builder.trusted_dir / "popnix_roads").rglob("*.jsonl")
    )
    if not has_trusted_popnix:
        print("  [ERROR] --live needs data/trusted/popnix_roads/ (run scripts/refresh_web_data.sh with a bucket)")
        return 1
    start_ts = live_start_ts_bkk()
    end_ts = resolve_end_ts_bkk(end_arg, "auto", True)
    print(f"  - Live window (BKK): {start_ts} .. {end_ts}")
    if end_ts < start_ts:
        print("  - Nothing to build: end is inside the study window")
        return 0
    built = builder.build_all(start_ts_bkk=start_ts, end_ts_bkk=end_ts, prefer_trusted=True)
    saved = builder.save_tables(built)
    print(f"  - anusawari_hourly (live): {len(built['anusawari_hourly']):,} rows -> {saved['anusawari_hourly']}")
    return 0


def resolve_end_ts_bkk(
    end_arg: str | None,
    source: str,
    has_trusted_popnix: bool,
    now_bkk: datetime | None = None,
) -> str:
    """Resolve --end CLI argument into 'YYYY-MM-DD HH:MM' (Bangkok time).

    - snapshot mode always uses DEFAULT_END_TS_BKK for reproducible CI replay.
    - explicit --end accepts 'YYYY-MM-DD' (normalized to 'YYYY-MM-DD 23:00') or 'YYYY-MM-DD HH:MM'.
    - auto mode with local trusted partitions defaults to yesterday 23:00 BKK.
    """
    if source == "snapshot":
        return DEFAULT_END_TS_BKK
    if end_arg:
        clean = end_arg.strip().replace("T", " ")
        if len(clean) == 10:
            datetime.strptime(clean, "%Y-%m-%d")
            return f"{clean} 23:00"
        datetime.strptime(clean[:16], "%Y-%m-%d %H:%M")
        return clean[:16]
    if not has_trusted_popnix:
        return DEFAULT_END_TS_BKK
    ref = now_bkk or datetime.now(BKK)
    yesterday = (ref - timedelta(days=1)).strftime("%Y-%m-%d")
    return f"{yesterday} 23:00"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", choices=("auto", "snapshot"), default="auto",
        help="Use source partitions when available, or replay the saved curated JSONL snapshot.",
    )
    parser.add_argument(
        "--end", default=None,
        help="End date/time in Bangkok time (YYYY-MM-DD or 'YYYY-MM-DD HH:MM'). Defaults to yesterday 23:00 when trusted partitions exist.",
    )
    parser.add_argument(
        "--live", action="store_true",
        help="Build only the hours after the study window into data/curated_live/ and skip the Q1/Q2 analysis.",
    )
    args = parser.parse_args()
    if args.live:
        if args.source == "snapshot":
            parser.error("--live reads trusted partitions; it cannot be used with --source snapshot")
        print("=== Building live hours after the study window for Khwaeng Anusawari ===")
        return run_live(args.end)
    print("=== Building Issue #24 Curated Tables for Khwaeng Anusawari ===")
    builder = AnusawariCuratedBuilder(base_dir=ROOT)
    has_trusted_popnix = (builder.trusted_dir / "popnix_roads").exists() and any(
        (builder.trusted_dir / "popnix_roads").rglob("*.jsonl")
    )
    end_ts_bkk = resolve_end_ts_bkk(args.end, args.source, has_trusted_popnix)
    print(f"  - End timestamp (BKK): {end_ts_bkk}")
    built = builder.build_all(
        end_ts_bkk=end_ts_bkk,
        prefer_trusted=args.source != "snapshot",
    )
    print(f"  - Input source: {built['input_source']}")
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
    with (out_dir / "q2_recommended_hotspots.csv").open("w", encoding="utf-8-sig", newline="") as f:
        if hotspots:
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
    md = _build_markdown_summary(hourly, events, coverage, q1, q2, built["input_source"])
    summary_path = out_dir / "analysis_summary.md"
    summary_path.write_text(md, encoding="utf-8")
    print(f"  - Saved summary report: {summary_path}")
    print("=== Issue #24 and Issue #25 Pipeline Completed Successfully ===")
    return 0


def _build_markdown_summary(hourly, events, coverage, q1, q2, input_source) -> str:
    ev_sum = q1["flood_events_summary"]
    dur_stats = ev_sum["uncensored_duration_hours_stats"]
    main_ev = q1["main_event_sep30_oct03"]["daily_breakdown"]
    ov = q2["sensor_overlap_metrics"]
    dist_sum = q2["distance_to_nearest_sensor_summary_m"]
    oct_case = q2["case_study_oct14_16"]
    hotspots = q2["recommended_sensor_hotspots_beyond_500m"]
    inputs = "snapshot ตาราง Curated (JSONL) ใน repo" if input_source == "snapshot" else "พาร์ทิชันข้อมูลต้นทางในเครื่อง"

    lines = [
        "# ผลการสร้างตาราง Curated (#24) และการวิเคราะห์ Q1–Q2 (#25): พื้นที่ศึกษาแขวงอนุสาวรีย์ เขตบางเขน",
        "",
        "> **ผู้รับผิดชอบ** `@nustapark6709650334` (Issue #24, Issue #25 Q1) และ `@ronnakrit303` (Issue #25 Q2)",
        f"> **ช่วงเวลาข้อมูล** {q1['study_window']} ตามเวลาไทย (UTC+7) สิ้นสุดที่วันสุดท้ายที่จบวันแล้ว",
        f"> **ข้อมูลที่ใช้รัน** {inputs}",
        "> **แหล่งข้อมูลและเครดิต (Attribution):** ข้อมูลระดับน้ำบนถนนและน้ำฝนรายชั่วโมงจาก สำนักการระบายน้ำ กรุงเทพมหานคร ผ่าน POPNIX Flood (`flood.pop.in.th`) ร่วมกับข้อมูลระดับน้ำคลองบางบัว (`BKK021`) และข้อมูลฝนบางสถานีจาก สถาบันสารสนเทศทรัพยากรน้ำ (สสน. / ThaiWater) และเรื่องร้องเรียนจาก Traffy Fondue",
        "",
        "---",
        "",
        "## 1. สรุปตาราง Curated พื้นที่ศึกษาแขวงอนุสาวรีย์ (Issue #24)",
        "",
        "| ชื่อตาราง | จำนวนแถว | หน่วยของตาราง (Grain) | ข้อตกลงคุณภาพข้อมูลที่บังคับใช้ |",
        "| :--- | :---: | :--- | :--- |",
        f"| `data/curated/anusawari_hourly` | **{len(hourly):,}** | 1 แถวต่อชั่วโมง | รวมชั่วโมงที่ไม่มีเหตุการณ์ แยกข้อมูลขาดหาย (`null`) จากค่าที่วัดได้ 0 และแสดงเพดานความลึก `≥ 20 ซม.` |",
        f"| `data/curated/flood_events` | **{len(events):,}** | 1 แถวต่อเหตุการณ์น้ำขัง (ห่างกันเกิน 3 ชม. นับแยก) | ติดธง `start_censored` สำหรับเหตุการณ์ที่มีน้ำขังอยู่แล้วเมื่อเริ่มเก็บข้อมูล |",
        f"| `data/curated/traffy_sensor_coverage` | **{len(coverage):,}** | 1 แถวต่อรายงานน้ำท่วมที่พิกัดอยู่ในแขวง | เก็บพิกัดกึ่งกลางกริดและเวลาเป็นรายชั่วโมง ตัดรหัสเรื่อง พิกัดจริง ข้อความและที่อยู่จากไฟล์เผยแพร่ |",
        "",
        "รันซ้ำจาก snapshot ด้วย `python -X utf8 scripts/run_anusawari_curated.py --source snapshot`",
        "",
        "---",
        "",
        "## 2. ผลการวิเคราะห์ Q1: ปริมาณฝน + ระดับน้ำคลองบางบัว (`BKK021`) $\\rightarrow$ น้ำขังบนถนนและระยะเวลาน้ำขัง",
        "",
        "### 2.1 ฝน ระดับคลอง และน้ำบนถนนช่วง 30 ก.ย. – 3 ต.ค. 2569",
        "| วันที่ | Freeboard คลอง BKK021 ต่ำสุด (ม.) | ชม. ที่คลองล้นตลิ่ง | ฝนสะสมรายวัน `r1h` (มม.) | Peak `r1h` / `r3h` (มม.) | ชม. ที่ถนนเจอน้ำ (`>= 1 ซม.`) | ชม. ที่ถนนท่วม (`>= 10 ซม.`) | ความลึกสูงสุดบนถนน | เรื่องน้ำท่วม Traffy (เรื่อง) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for d in main_ev:
        freeboard = f"{d['min_freeboard_m']:+.3f}" if d["min_freeboard_m"] is not None else "—"
        lines.append(
            f"| **{d['dt']}** | `{freeboard}` | {d['canal_overflow_hours']} ชม. | {d['rain_daily_sum_r1h_mm']} | {d['peak_r1h_mm']} / {d['peak_r3h_mm']} | **{d['road_wet_hours']} ชม.** ({d['wet_window_hours']}) | {d['road_wet_10cm_hours']} ชม. | **{d['max_road_depth_display'] or '—'}** | {d['traffy_flood_reports']} |"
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
        q1["key_findings"][0],
        "",
        q1["key_findings"][-1],
        "",
        "### 2.3 สรุประยะเวลาน้ำขังจาก `flood_events` (ตัด `start_censored = true` ออกตามข้อตกลง)",
        f"- **จำนวนเหตุการณ์น้ำขังทั้งหมด:** **{ev_sum['total_events_detected']} ครั้ง**",
        f"- ตัดออกจากสถิติระยะเวลา **{ev_sum['excluded_start_censored_count']} ครั้ง** เพราะพบว่ามีน้ำขังอยู่แล้วเมื่อเริ่มเก็บข้อมูล",
        f"- สรุป {ev_sum['uncensored_events_count']} เหตุการณ์ที่ใช้คำนวณสถิติได้",
        f"  - ระยะเวลาจากชั่วโมงแรกถึงชั่วโมงสุดท้ายที่ตรวจพบ ต่ำสุด **{dur_stats['min']} ชม.** ค่ากลาง **{dur_stats['median']} ชม.** (IQR `{dur_stats['p25']}–{dur_stats['p75']} ชม.`) สูงสุด **{dur_stats['max']} ชม.**",
        f"  - เหตุการณ์ที่ความลึกตั้งแต่ `10 ซม.` ขึ้นไป: **{ev_sum['uncensored_events_reaching_10cm_count']} ครั้ง** (และแตะเพดาน `≥ 20 ซม.` จำนวน **{ev_sum['uncensored_events_reaching_ceiling_20cm_count']} ครั้ง**)",
        "",
        "---",
        "",
        "## 3. ผล Q2 เรื่องร้องเรียน Traffy ที่ตรงกับเซ็นเซอร์และกลุ่มรายงานนอกรัศมี 500 ม.",
        "",
        "### 3.1 สัดส่วนเรื่องน้ำท่วมที่เกิดตอนเซ็นเซอร์เจอน้ำ (`±1 ชั่วโมง` และชั่วโมงเดียวกัน)",
        "",
        f"ในตาราง `±1 ชม.` หมายถึง {q2['time_match_method']} เวลาแจ้งเป็นเวลาที่มีคนส่งรายงาน",
        "",
        "| วิธีคัดกรองเรื่องน้ำท่วมในแขวงอนุสาวรีย์ | จำนวนเรื่องน้ำท่วมทั้งหมด | ตรงกับเวลาที่เซ็นเซอร์ในแขวงเจอน้ำ (`±1 ชม.`) | ตรงกับเวลาที่เซ็นเซอร์ในแขวงเจอน้ำ (ชม. เดียวกัน) | ตรงกับเซ็นเซอร์ตัวที่ใกล้จุดแจ้งที่สุด (`±1 ชม.`) |",
        "| :--- | :---: | :---: | :---: | :---: |",
        f"| **พิกัด Point-in-Polygon (`TH100502`)** | **{q2['total_flood_complaints_evaluated_pip']} เรื่อง** | **{ov['khwaeng_any_sensor_wet_pm1h']['matched_complaints']} เรื่อง ({ov['khwaeng_any_sensor_wet_pm1h']['match_pct']}%)** | {ov['khwaeng_any_sensor_wet_exact_hour']['matched_complaints']} เรื่อง ({ov['khwaeng_any_sensor_wet_exact_hour']['match_pct']}%) | {ov['nearest_sensor_wet_pm1h']['matched_complaints']} เรื่อง ({ov['nearest_sensor_wet_pm1h']['match_pct']}%) |",
        f"| **พิกัดในแขวงและมีชื่อแขวงในที่อยู่** | **{ov['address_based_subset_pm1h']['total_complaints']} เรื่อง** | **{ov['address_based_subset_pm1h']['matched_complaints']} เรื่อง ({ov['address_based_subset_pm1h']['match_pct']}%)** | - | - |",
        "",
        "### 3.2 กรณีศึกษา 14–16 ต.ค. 2569",
        "",
        oct_case["description"],
        "",
        "| วันที่ | เรื่องน้ำท่วม Traffy (Point-in-Polygon) | เรื่องน้ำท่วม Traffy (ตามชื่อในที่อยู่) | ชม. ที่เซ็นเซอร์ถนนเจอน้ำ | ความลึกสูงสุดที่เซ็นเซอร์วัดได้ | เรื่องที่ห่างเซ็นเซอร์ `> 500 ม.` | ระยะห่างเซ็นเซอร์ค่ากลาง (ม.) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for d in oct_case["daily_breakdown"]:
        lines.append(
            f"| **{d['dt']}** | **{d['traffy_flood_reports_pip']} เรื่อง** | {d['traffy_flood_reports_address']} เรื่อง | **{d['sensor_wet_hours']} ชม.** | {d['max_depth_display'] or '—'} | {d['reports_beyond_500m']} เรื่อง | {d['median_dist_to_sensor_m']} ม. |"
        )

    lines.extend([
        "",
        f"### 3.3 จุดกระจุกตัวของเรื่องร้องเรียนที่ห่างเซ็นเซอร์เกิน 500 เมตร ({dist_sum['beyond_500m_count']} / {q2['total_flood_complaints_evaluated_pip']} เรื่อง = {dist_sum['beyond_500m_pct']}%)",
        "",
        f"คำนวณเกณฑ์ 500 เมตรจากพิกัดจริงก่อนลดความละเอียด จากนั้นรวมรายงานด้วยกริด {q2['public_grid_degrees']} องศา (ประมาณ 300 เมตร) แสดงเฉพาะกริดที่มีอย่างน้อย 3 เรื่อง ค่าระยะห่างรายงานที่เผยแพร่ปัดทีละ {dist_sum['distance_step_m']} เมตร",
        "",
        "| อันดับ | กึ่งกลางกริด `(lat, lon)` | จำนวนเรื่องน้ำท่วม | เรื่องในช่วง 14–16 ต.ค. | เซ็นเซอร์ที่ใกล้กึ่งกลางกริดที่สุด | ระยะจากกึ่งกลางกริด (ม.) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for hs in hotspots:
        lines.append(
            f"| **#{hs['hotspot_rank']}** | `({hs['recommended_sensor_lat']}, {hs['recommended_sensor_lon']})` | **{hs['flood_complaints_count']} เรื่อง** | {hs['complaints_during_oct14_16']} เรื่อง | `{hs['nearest_existing_sensor_code']}` | {hs['distance_to_nearest_sensor_m']} ม. |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 4. กราฟประกอบใน `evidence/analysis/`",
        "1. [`fig1_main_event_sep30_oct03.svg`](./fig1_main_event_sep30_oct03.svg) — เหตุการณ์หลัก `30 ก.ย. – 3 ต.ค. 2569` (ฝน `r1h`, Freeboard คลองบางบัว, ความลึกน้ำบนถนนเพดาน `≥ 20 ซม.`, และยอดแจ้ง Traffy รายชั่วโมง)",
        "2. [`fig2_q1_rain_freeboard_vs_road_depth.svg`](./fig2_q1_rain_freeboard_vs_road_depth.svg) — ความสัมพันธ์ระหว่างฝนสะสม `r3h` กับ Freeboard คลองบางบัว แยกตามระดับน้ำขังบนถนน",
        "3. [`fig3_q2_daily_sensor_vs_traffy_oct.svg`](./fig3_q2_daily_sensor_vs_traffy_oct.svg) — เปรียบเทียบชั่วโมงน้ำขังจากเซ็นเซอร์กับเรื่องร้องเรียนน้ำท่วม Traffy รายวัน ชี้เป้ากรณีศึกษา `14–16 ต.ค.`",
        "4. [`fig4_q2_sensor_coverage_hotspots_map.svg`](./fig4_q2_sensor_coverage_hotspots_map.svg) — ขอบเขตแขวงอนุสาวรีย์ รัศมีอ้างอิง 500 เมตรรอบเซ็นเซอร์ และกึ่งกลางกริดของกลุ่มรายงานที่อยู่ไกล",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
