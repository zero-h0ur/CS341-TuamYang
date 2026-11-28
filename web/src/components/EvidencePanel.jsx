import React from "react";
import { BarChart3, Info, AlertCircle, Droplets, FileText } from "lucide-react";
import { describeBaselineComparison, formatTierEvidence } from "../domain/riskEvaluator.js";
import { canDriveSceneAndTier } from "../domain/dataStatus.js";

const TIER_ORDER = ["CRITICAL_OVERFLOW", "HIGH_ALERT", "WATCH", "NORMAL", "NO_TELEMETRY"];

export default function EvidencePanel({
  meta,
  station,
  replay,
  currentHour,
  activeTier,
  activeFreeboardCm,
  dataStatus,
  appMode,
}) {
  const tierMetaMap = Object.fromEntries(meta.risk_tiers.map((t) => [t.id, t]));
  const evidence = formatTierEvidence(activeTier.id, replay.tier_summary, meta.scope);
  const baselineText = describeBaselineComparison(
    activeFreeboardCm,
    station.baseline_percentiles,
    dataStatus
  );
  const ovCmp = replay.overflow_vs_non_overflow;
  const comp = station.event_completeness;
  const base = station.baseline_percentiles;

  return (
    <section className="panel-card evidence-panel">
      <div className="panel-header">
        <div>
          <span className="section-tag tag-real">ข้อมูลจริงจาก Pipeline</span>
          <h2>หลักฐานจากเหตุการณ์ 24–26 ก.ย. 2569 — แขวง{meta.scope.khwaeng}</h2>
        </div>
        <span
          className="tier-pill"
          style={{ backgroundColor: activeTier.color }}
        >
          {activeTier.label_th}
        </span>
      </div>

      {/* Current Hour / Active Telemetry Summary */}
      <div className="metric-grid">
        <div className="metric-box">
          <span className="metric-label">สถานีตรวจวัด (น้ำ &amp; ฝน)</span>
          <strong className="metric-value-sm">{station.station_name_th} (ID {station.api_station_id})</strong>
          <span className="metric-sub">{station.location_note}</span>
        </div>

        <div className="metric-box">
          <span className="metric-label">ระยะพ้นตลิ่ง {appMode === "whatif" ? "(ค่าทดลองสมมติ)" : "(ต่ำสุดในชั่วโมง)"}</span>
          <strong className="metric-value">
            {canDriveSceneAndTier(dataStatus) && activeFreeboardCm !== null
              ? `${activeFreeboardCm > 0 ? "+" : ""}${activeFreeboardCm.toFixed(1)} ซม.`
              : "ไม่มีข้อมูล"}
          </strong>
          <span className="metric-sub">
            ตลิ่ง {station.min_bank_msl.toFixed(2)} m MSL
            {appMode === "replay" && currentHour
              ? ` · ${currentHour.label_th} (${currentHour.readings_count}/6 ช่อง)`
              : ""}
          </span>
        </div>

        <div className="metric-box">
          <span className="metric-label">รายงาน Traffy ในชั่วโมงนี้</span>
          <strong className="metric-value">
            {currentHour ? `${currentHour.flood_reports}/${currentHour.total_reports}` : "—"}
          </strong>
          <span className="metric-sub">
            {currentHour
              ? currentHour.total_reports === 0
                ? "0 รายงาน (ไม่มีการแจ้งเหตุในชั่วโมงนี้)"
                : `น้ำท่วม ${currentHour.flood_reports} · ไม่แน่ชัด ${currentHour.uncertain_reports}`
              : ""}
          </span>
        </div>

        <div className="metric-box">
          <span className="metric-label">ฝนรายวัน ({currentHour?.dt || "24–26 ก.ย."})</span>
          <strong className="metric-value">
            {currentHour?.rainfall_daily_mm !== null && currentHour?.rainfall_daily_mm !== undefined
              ? `${currentHour.rainfall_daily_mm.toFixed(1)} มม./วัน`
              : "ไม่มีข้อมูล"}
          </strong>
          <span className="metric-sub">ยังไม่ยืนยันเวลาตัดรอบวัน (ไม่สรุป lag)</span>
        </div>
      </div>

      {/* Active Tier Empirical Evidence Box */}
      <div className="callout-box">
        <div className="callout-title">
          <BarChart3 size={16} />
          <span>หลักฐานในระดับ "{activeTier.label_th}" ({activeTier.range_th})</span>
        </div>
        <p className="callout-headline">{evidence.headlineTh}</p>
        <p className="callout-detail">{evidence.detailTh}</p>
        <p className="callout-baseline">
          <Droplets size={14} className="inline-icon" /> {baselineText}
        </p>
      </div>

      {/* Overflow vs Non-Overflow Comparison */}
      <div className="subsection">
        <h3>เปรียบเทียบช่วงล้นตลิ่ง vs ช่วงไม่ล้นตลิ่ง (กริดเต็ม 71 ชม. ไม่รวม NO_TELEMETRY 1 ชม.)</h3>
        <div className="compare-grid">
          <div className="compare-card compare-overflow">
            <span className="compare-label">ช่วงล้นตลิ่ง (≤ 0 ซม.)</span>
            <strong>
              {ovCmp.overflow.has_enough_n
                ? `${ovCmp.overflow.flood_ratio_pct}%`
                : "ยังสรุปไม่ได้"}
            </strong>
            <span className="compare-n">
              {ovCmp.overflow.flood_reports}/{ovCmp.overflow.total_reports} รายงาน · {ovCmp.overflow.hours_total} ชม. (0 รายงาน {ovCmp.overflow.hours_zero_reports} ชม.)
            </span>
          </div>

          <div className="compare-card compare-non-overflow">
            <span className="compare-label">ช่วงไม่ล้นตลิ่ง (WATCH + HIGH_ALERT + NORMAL)</span>
            <strong>
              {ovCmp.non_overflow.has_enough_n
                ? `${ovCmp.non_overflow.flood_ratio_pct}%`
                : "ยังสรุปไม่ได้ (n น้อย)"}
            </strong>
            <span className="compare-n">
              {ovCmp.non_overflow.flood_reports}/{ovCmp.non_overflow.total_reports} รายงาน (ไม่แน่ชัด {ovCmp.non_overflow.uncertain_reports}) · {ovCmp.non_overflow.hours_total} ชม. (0 รายงาน {ovCmp.non_overflow.hours_zero_reports} ชม.)
            </span>
          </div>
        </div>
        <p className="confounding-warning">
          <AlertCircle size={14} className="inline-icon" />{" "}
          <strong>ข้อจำกัดสำคัญ:</strong> {ovCmp.confounding_note} — ข้อมูลนี้มาจากแขวงเดียว ({meta.scope.khwaeng}) และเหตุการณ์พายุเดียว (24–26 ก.ย. 2569) รายงาน Traffy เป็นเพียงคำร้องที่ประชาชนแจ้ง ไม่ใช่ทุกจุดที่ท่วมจริง
        </p>
      </div>

      {/* Full 72-hour Tier Table */}
      <div className="subsection">
        <h3>ตารางสรุปรายระดับความเสี่ยง (กริดเต็ม 72 ชม.)</h3>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>ระดับ (เกณฑ์จาก Pipeline)</th>
                <th>ชม. (มีรายงาน / 0)</th>
                <th>น้ำท่วม / ทั้งหมด (n)</th>
                <th>สัดส่วน</th>
              </tr>
            </thead>
            <tbody>
              {TIER_ORDER.map((tid) => {
                const row = replay.tier_summary[tid];
                const tMeta = tierMetaMap[tid];
                if (!row || !tMeta) return null;
                return (
                  <tr key={tid} className={activeTier.id === tid ? "row-active" : ""}>
                    <td>
                      <span className="dot" style={{ backgroundColor: tMeta.color }} />
                      {tMeta.label_th}
                    </td>
                    <td>
                      {row.hours_total} ({row.hours_with_reports}/{row.hours_zero_reports})
                    </td>
                    <td>
                      {row.flood_reports}/{row.total_reports}
                      {row.uncertain_reports > 0 ? ` (ไม่แน่ชัด ${row.uncertain_reports})` : ""}
                    </td>
                    <td>
                      {tid === "NO_TELEMETRY"
                        ? "แยกออก"
                        : row.has_enough_n
                          ? `${row.flood_ratio_pct}%`
                          : "ยังสรุปไม่ได้"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Daily Summary Table */}
      <div className="subsection">
        <h3>สรุปรายวันในเหตุการณ์ (24–26 ก.ย. 2569 เวลาไทย)</h3>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>วันที่</th>
                <th>ข้อมูลน้ำ / ล้น</th>
                <th>ตลิ่งต่ำสุด</th>
                <th>ฝนรายวัน*</th>
                <th>Traffy น้ำท่วม/ทั้งหมด</th>
              </tr>
            </thead>
            <tbody>
              {replay.daily_summary.map((d) => (
                <tr key={d.dt}>
                  <td>{d.dt}</td>
                  <td>{d.hours_with_wl}/24 ชม. (ล้น {d.hours_overflow})</td>
                  <td>
                    {d.min_freeboard_m !== null
                      ? `${d.min_freeboard_m > 0 ? "+" : ""}${(d.min_freeboard_m * 100).toFixed(1)} ซม.`
                      : "—"}
                  </td>
                  <td>{d.rainfall_daily_mm !== null ? `${d.rainfall_daily_mm.toFixed(1)} มม.` : "—"}</td>
                  <td>
                    {d.flood_reports}/{d.total_reports}{" "}
                    {d.has_enough_n ? `(${d.flood_ratio_pct}%)` : "(n น้อย)"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="footnote">*{meta.rain_daily_note}</p>
      </div>

      {/* Data Completeness, Aggregation & Baseline Reference */}
      <div className="subsection meta-details">
        <h3><FileText size={14} className="inline-icon" /> ความครบถ้วนข้อมูลและช่วงอ้างอิงปกติ</h3>
        <ul>
          <li>
            <strong>ความครบถ้วนสถานี 1 ช่วงเหตุการณ์:</strong> {comp.valid_10min_slots}/{comp.expected_10min_slots} ช่อง 10 นาที ({comp.completeness_pct}%) · มีข้อมูล {comp.hours_with_telemetry}/{comp.expected_hours} ชม. (ขาดช่วง 26 ก.ย. 22:10–23:50 น.)
          </li>
          <li>
            <strong>วิธีรวมระยะพ้นตลิ่งรายชั่วโมง:</strong> {meta.waterlevel_aggregation_method}
          </li>
          <li>
            <strong>ค่าปกติ ({base.label_th}, สถานี 1):</strong> P25 = +{base.freeboard_cm.p25} ซม., P50 = +{base.freeboard_cm.p50} ซม., P90 = +{base.freeboard_cm.p90} ซม. (n = {base.n_readings.toLocaleString()}/{base.expected_slots.toLocaleString()} ช่อง 10 นาที, {base.completeness_pct}%)
          </li>
          <li>
            <Info size={13} className="inline-icon" /> <strong>การตัดขอบเขตเวลา:</strong> 24–26 ก.ย. 2569 เวลาไทย ({meta.event_window.start_utc} ถึง {meta.event_window.end_utc})
          </li>
        </ul>
      </div>
    </section>
  );
}
