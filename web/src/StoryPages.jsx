import React, { useEffect, useState } from "react";
import { ArrowRight, CalendarDays, ChevronLeft, ChevronRight, MapPin, Pause, Play } from "lucide-react";
import { CanalPlot, ReportBars } from "./components/ReplayChart.jsx";
import { hasUsableCanalReading } from "./domain/dataStatus.js";

export function describeCanalLevel(freeboardCm) {
  if (!Number.isFinite(freeboardCm)) return "ไม่มีข้อมูลระดับน้ำ";
  if (freeboardCm === 0) return "เท่าขอบตลิ่ง";
  return (freeboardCm < 0 ? "สูงกว่าขอบตลิ่ง " : "ต่ำกว่าขอบตลิ่ง ") + Math.abs(freeboardCm).toFixed(1) + " ซม.";
}

export const eventDates = "24–26 ก.ย. 2569";

export function HomePage({ bundle }) {
  const { replay, station, meta } = bundle;
  const peak = replay.peak_overflow_hour;
  const peakHour = replay.timeline[peak.index];
  const peakAvailable = hasUsableCanalReading(peakHour, station);
  const firstOverflow = replay.first_overflow_hour;
  const highHours = replay.overflow_vs_non_overflow.overflow.hours_total;

  return (
    <div className="home-page">
      <section className="hero" aria-labelledby="home-title">
        <div className="hero-story">
          <h1 id="home-title">เหตุการณ์น้ำท่วม<br />ที่อนุสาวรีย์</h1>
          <p className="location"><MapPin size={17} aria-hidden="true" /> แขวง{meta.scope.khwaeng} เขต{meta.scope.khet} <span>{eventDates}</span></p>
          <p className="hero-summary">
            ระดับน้ำคลองบางบัวสูงเกินขอบตลิ่ง ระหว่างเหตุการณ์มีรายงาน Traffy ที่เข้าข่ายน้ำท่วม
            {" "}{replay.total_flood_reports} รายงานในแขวงอนุสาวรีย์
          </p>
          <a className="button button-primary hero-action" href="#/replay">
            ดูเหตุการณ์ย้อนหลัง <ArrowRight size={18} aria-hidden="true" />
          </a>
        </div>
        <figure className="hero-figure">
          <div className="hero-figure-label">
            <h2>ระดับน้ำคลองบางบัว</h2>
            <span>{replay.total_hours} ชั่วโมง</span>
          </div>
          <CanalPlot timeline={replay.timeline} station={station} selectedIndex={peak.index} />
          <figcaption className="peak-caption">
            <span className="peak-dot" aria-hidden="true" />
            <div>
              <span>จุดสูงสุดในช่วงที่ศึกษา · {peak.label_th} น.</span>
              <strong>{describeCanalLevel(peakAvailable ? peak.min_freeboard_cm : null)}</strong>
            </div>
          </figcaption>
        </figure>
      </section>
      <section className="story-summary" aria-labelledby="story-summary-title">
        <h2 id="story-summary-title">ภาพรวมในสามวัน</h2>
        <div>
          {firstOverflow && (
            <p>สถานีเริ่มวัดน้ำได้ถึงขอบตลิ่งหรือสูงกว่าในช่วง{" "}
              <a href={"#/replay?hour=" + firstOverflow.index}>{firstOverflow.label_th} น.</a>{" "}
              และพบระดับน้ำถึงเกณฑ์นี้ใน <strong>{highHours} ชั่วโมง</strong> ตลอดช่วงที่ศึกษา</p>
          )}
          <p className="subtle">ระดับน้ำมาจากสถานี{station.station_name_th} ส่วน Traffy ใช้เวลาแจ้งเรื่องของประชาชน</p>
        </div>
      </section>
    </div>
  );
}

export function ReplayPage({ bundle, initialHour }) {
  const { replay, station } = bundle;
  const { timeline, peak_overflow_hour: peak } = replay;
  const [selectedIndex, setSelectedIndex] = useState(timeline[initialHour]?.index ?? peak.index);
  const [isPlaying, setIsPlaying] = useState(false);
  const hour = timeline[selectedIndex];
  const hasCanalReading = hasUsableCanalReading(hour, station);
  const lastIndex = timeline.length - 1;

  useEffect(() => {
    if (!isPlaying) return;
    if (selectedIndex >= lastIndex) {
      setIsPlaying(false);
      return;
    }
    const timer = window.setTimeout(() => setSelectedIndex((index) => index + 1), 640);
    return () => window.clearTimeout(timer);
  }, [isPlaying, lastIndex, selectedIndex]);

  function chooseHour(index) {
    setIsPlaying(false);
    setSelectedIndex(index);
  }

  function togglePlay() {
    if (!isPlaying && selectedIndex === lastIndex) setSelectedIndex(0);
    setIsPlaying((playing) => !playing);
  }

  return (
    <div className="inner-page replay-page">
      <header className="page-heading">
        <h1>ดูเหตุการณ์ย้อนหลัง</h1>
        <p>เลือกชั่วโมงเพื่อดูระดับน้ำคลองบางบัวและรายงาน Traffy ในแขวงอนุสาวรีย์</p>
        <p className="page-date"><CalendarDays size={17} aria-hidden="true" /> {eventDates} · เวลาไทย</p>
      </header>
      <section className="replay-layout" aria-labelledby="timeline-heading">
        <div className="timeline">
          <div className="timeline-heading">
            <h2 id="timeline-heading">ระดับน้ำเทียบขอบตลิ่ง</h2>
            <p className="subtle">ค่าสูงสุดในแต่ละชั่วโมง · สถานี{station.station_name_th}</p>
          </div>
          <div className="replay-reading" aria-live={isPlaying ? "off" : "polite"} aria-atomic="true">
            <time dateTime={hour.timestamp_bkk}>{hour.label_th} น.</time>
            <strong>{describeCanalLevel(hasCanalReading ? hour.min_freeboard_cm : null)}</strong>
            {selectedIndex === peak.index && hasCanalReading && <span>ระดับน้ำสูงสุดที่วัดได้</span>}
          </div>
          <CanalPlot timeline={timeline} station={station} selectedIndex={selectedIndex} showMissing />
          <div className="time-control">
            <label htmlFor="replay-hour">เลือกชั่วโมง</label>
            <div className="time-stepper">
              <button className="button button-outline step-button" type="button" aria-label="ชั่วโมงก่อนหน้า"
                disabled={selectedIndex === 0} onClick={() => chooseHour(selectedIndex - 1)}>
                <ChevronLeft size={20} aria-hidden="true" />
              </button>
              <input id="replay-hour" type="range" min="0" max={lastIndex} value={selectedIndex}
                aria-valuetext={hour.label_th + " น."} onChange={(event) => chooseHour(Number(event.target.value))} />
              <button className="button button-outline step-button" type="button" aria-label="ชั่วโมงถัดไป"
                disabled={selectedIndex === lastIndex} onClick={() => chooseHour(selectedIndex + 1)}>
                <ChevronRight size={20} aria-hidden="true" />
              </button>
            </div>
            <div className="time-jumps">
              <button type="button" className="button button-outline" onClick={togglePlay}>
                {isPlaying ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
                {isPlaying ? "หยุดเล่น" : "เล่นตามเวลา"}
              </button>
              <button className="text-button" type="button" onClick={() => chooseHour(0)}>เริ่มจากวันแรก</button>
              <button className="text-button" type="button" onClick={() => chooseHour(peak.index)}>ไปจุดน้ำสูงสุด</button>
            </div>
          </div>
        </div>
        <aside className="hour-summary" aria-labelledby="hour-heading">
          <h2 id="hour-heading">ฝนและรายงาน Traffy</h2>
          <dl className="hour-details">
            <div>
              <dt>เข้าข่ายน้ำท่วมในชั่วโมงนี้</dt>
              <dd>{hour.flood_reports} <small>จาก {hour.total_reports} รายงาน</small></dd>
            </div>
            <div>
              <dt>ฝนรวมของวัน</dt>
              <dd>{Number.isFinite(hour.rainfall_daily_mm) ? hour.rainfall_daily_mm.toFixed(1) + " มม." : "ไม่มีข้อมูล"}</dd>
            </div>
          </dl>
          <a className="button button-outline" href={"#/simulate?hour=" + selectedIndex}>
            ทดลองกับบ้าน 3D <ArrowRight size={16} aria-hidden="true" />
          </a>
        </aside>
      </section>
      <details className="disclosure secondary-chart">
        <summary>ดูจำนวนรายงาน Traffy ตลอด 72 ชั่วโมง</summary>
        <ReportBars timeline={timeline} selectedIndex={selectedIndex} />
      </details>
      <div className="page-next">
        <a className="text-link" href={"#/analysis?hour=" + selectedIndex}>อ่านผลวิเคราะห์ <ArrowRight size={17} aria-hidden="true" /></a>
      </div>
    </div>
  );
}
