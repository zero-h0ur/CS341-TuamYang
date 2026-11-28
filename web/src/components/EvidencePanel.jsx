import React from "react";
import { ArrowLeft, CalendarDays } from "lucide-react";
import MiniContextMap from "./MiniContextMap.jsx";
import { eventDates } from "../StoryPages.jsx";

function ReportShare({ title, result }) {
  return (
    <div className="report-share">
      <h3>{title}</h3>
      <p className="ratio">
        <strong>{result.flood_reports}</strong>
        <span>จาก {result.total_reports} รายงาน</span>
      </p>
      {result.has_enough_n ? (
        <p className="share-detail">{result.flood_ratio_pct.toFixed(2)}% จากช่วง {result.hours_total} ชั่วโมง</p>
      ) : (
        <p className="share-detail share-limited">รายงานต่ำกว่าเกณฑ์เปรียบเทียบ <span>ในช่วง {result.hours_total} ชั่วโมง</span></p>
      )}
    </div>
  );
}

export default function EvidencePanel({ bundle, sourceHour }) {
  const { meta, station, replay, khwaengMap } = bundle;
  const comparison = replay.overflow_vs_non_overflow;
  const completeness = station.event_completeness;
  const baseline = station.baseline_percentiles;
  const replayHref = replay.timeline[sourceHour] ? "#/replay?hour=" + sourceHour : "#/replay";
  const dateLabel = (date) => replay.timeline.find((hour) => hour.dt === date)?.label_th.split(" 00:00")[0] ?? date;

  return (
    <div className="inner-page analysis-page">
      <header className="page-heading">
        <h1>ผลวิเคราะห์</h1>
        <p>เปรียบเทียบรายงานน้ำท่วมในช่วงที่ระดับน้ำคลองอยู่เหนือและใต้ขอบตลิ่ง</p>
        <p className="page-date"><CalendarDays size={17} aria-hidden="true" /> {eventDates} · แขวง{meta.scope.khwaeng}</p>
      </header>
      <section className="analysis-result" aria-labelledby="report-comparison">
        <h2 id="report-comparison">มีรายงานน้ำท่วมในช่วงไหน</h2>
        <p>ตัวเลขแสดงจำนวนเรื่องที่เข้าข่ายน้ำท่วม เทียบกับรายงาน Traffy ทั้งหมดในแต่ละกลุ่ม</p>
        <div className="share-grid">
          <ReportShare title="น้ำถึงขอบตลิ่งหรือสูงกว่า" result={comparison.overflow} />
          <ReportShare title="น้ำต่ำกว่าขอบตลิ่ง" result={comparison.non_overflow} />
        </div>
        <div className="evidence-note">
          <p><strong>อ่านตัวเลขอย่างไร</strong> กลุ่มที่น้ำต่ำกว่าขอบตลิ่งมีเพียง {comparison.non_overflow.total_reports} รายงาน
            จึงต่ำกว่าเกณฑ์ขั้นต่ำ {meta.min_sample_thresholds.min_reports_for_ratio} รายงานที่ทีมใช้ในการเปรียบเทียบ</p>
          <p>ฝนและระดับน้ำคลองเปลี่ยนพร้อมกันในช่วงเหตุการณ์ ข้อมูลชุดนี้จึงยังแยกผลของทั้งสองปัจจัยไม่ได้</p>
        </div>
      </section>
      <section className="analysis-details" aria-labelledby="details-heading">
        <h2 id="details-heading">ข้อมูลประกอบ</h2>
        <details className="disclosure">
          <summary>ดูฝนและจำนวนรายงานรายวัน</summary>
          <div className="table-scroll">
            <table>
              <caption className="sr-only">ปริมาณฝนและรายงาน Traffy รายวัน</caption>
              <thead><tr><th scope="col">วันที่</th><th scope="col">ฝนรวม</th><th scope="col">น้ำท่วม / ทั้งหมด</th></tr></thead>
              <tbody>
                {replay.daily_summary.map((day) => (
                  <tr key={day.dt}>
                    <th scope="row">{dateLabel(day.dt)}</th>
                    <td>{Number.isFinite(day.rainfall_daily_mm) ? day.rainfall_daily_mm.toFixed(1) + " มม." : "ไม่มีข้อมูล"}</td>
                    <td>{day.flood_reports} / {day.total_reports}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="subtle">ฝนเป็นยอดรวมรายวัน เวลาของ Traffy คือเวลาที่ประชาชนส่งรายงาน</p>
        </details>
        <details className="disclosure">
          <summary>ดูจำนวนรายงานแยกตามระดับน้ำ</summary>
          <p className="subtle">ระยะเทียบขอบตลิ่งใช้ระดับน้ำสูงสุดที่วัดได้ในแต่ละชั่วโมง</p>
          <div className="table-scroll">
            <table>
              <caption className="sr-only">รายงาน Traffy แยกตามระดับน้ำคลอง</caption>
              <thead><tr><th scope="col">ระดับน้ำ</th><th scope="col">ชั่วโมง</th><th scope="col">น้ำท่วม / ทั้งหมด</th></tr></thead>
              <tbody>
                {[
                  ["CRITICAL_OVERFLOW", "ถึงขอบตลิ่งหรือสูงกว่า"],
                  ["HIGH_ALERT", "ต่ำกว่าไม่เกิน 50 ซม."],
                  ["WATCH", "ต่ำกว่ามากกว่า 50 ถึง 100 ซม."],
                  ["NORMAL", "ต่ำกว่ามากกว่า 100 ซม."],
                  ["NO_TELEMETRY", "ไม่มีข้อมูลระดับน้ำ"],
                ].map(([id, label]) => {
                  const group = replay.tier_summary[id];
                  return <tr key={id}><th scope="row">{label}</th><td>{group.hours_total}</td><td>{group.flood_reports} / {group.total_reports}</td></tr>;
                })}
              </tbody>
            </table>
          </div>
        </details>
        <details className="disclosure">
          <summary>ดูที่มาของข้อมูลและช่วงที่ขาดหาย</summary>
          <ul className="source-list">
            <li><strong>ThaiWater</strong> สถานี{station.station_name_th} ({station.tele_station_oldcode})
              มีข้อมูลระดับน้ำ {completeness.valid_10min_slots} จาก {completeness.expected_10min_slots} จุดวัดทุก 10 นาทีในช่วงเหตุการณ์
              ช่วงอ้างอิง {baseline.label_th.replace("ช่วงอ้างอิง ", "")} มี {baseline.n_readings.toLocaleString("th-TH")} ค่าที่ใช้ได้</li>
            <li><strong>Traffy Fondue</strong> มี {replay.total_reports} รายงานในชุดที่ใช้วิเคราะห์
              ระบบจัดเป็นน้ำท่วม {replay.total_flood_reports} รายงานจากข้อความแจ้งเหตุ</li>
            <li>การเปรียบเทียบระดับน้ำกับ Traffy เว้น {comparison.excluded_no_telemetry_hours} ชั่วโมง
              ที่ไม่มีข้อมูลระดับน้ำ ซึ่งมี Traffy {comparison.excluded_no_telemetry_reports} รายงาน</li>
            <li>ผลนี้ครอบคลุมเหตุการณ์สามวันในแขวงอนุสาวรีย์ จำนวนรายงานขึ้นอยู่กับการแจ้งเหตุของประชาชน</li>
          </ul>
        </details>
        <details className="disclosure">
          <summary>ดูตำแหน่งสถานีและจุดเฉลี่ยรายงาน</summary>
          <MiniContextMap khwaengMap={khwaengMap} />
        </details>
      </section>
      <div className="page-next">
        <a className="text-link" href={replayHref}><ArrowLeft size={17} aria-hidden="true" /> กลับไปดูเหตุการณ์ย้อนหลัง</a>
      </div>
    </div>
  );
}
