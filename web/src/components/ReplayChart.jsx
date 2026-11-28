import React from "react";
import { hasUsableCanalReading } from "../domain/dataStatus.js";

function dayBreaks(timeline) {
  return timeline.flatMap((hour, index) => index === 0 || hour.dt !== timeline[index - 1].dt
    ? [{ index, label: hour.label_th.replace(/\s+\d{2}:\d{2}$/, "") }]
    : []);
}

export function CanalPlot({ timeline, station, selectedIndex, showMissing = false }) {
  const levels = timeline.map((hour) =>
    hasUsableCanalReading(hour, station)
      ? -hour.min_freeboard_cm
      : null,
  );
  const max = Math.max(50, Math.ceil(Math.max(...levels) / 50) * 50);
  const min = Math.min(-50, Math.floor(Math.min(...levels) / 50) * 50);
  const x = (index) => (index / Math.max(1, levels.length - 1)) * 100;
  const y = (level) => ((max - level) / (max - min)) * 100;
  const ticks = [max, 0, min];
  const points = [];
  let segment = [];
  levels.forEach((level, index) => {
    if (level !== null) {
      segment.push(x(index) + "," + y(level));
    } else if (segment.length) {
      points.push(segment.join(" "));
      segment = [];
    }
  });
  if (segment.length) points.push(segment.join(" "));
  const days = dayBreaks(timeline);
  const selectedLevel = levels[selectedIndex];
  const missingBands = showMissing ? levels.flatMap((level, index) => {
    if (level !== null) return [];
    const left = x(Math.max(0, index - 0.5));
    const right = x(Math.min(levels.length - 1, index + 0.5));
    return [{ index, left, width: right - left }];
  }) : [];

  return (
    <>
    <div className="chart" role="img" aria-label={"ระดับน้ำคลองเทียบกับขอบตลิ่งตลอด " + timeline.length + " ชั่วโมง"}>
      <div className="chart-axis" aria-hidden="true">
        {ticks.map((value) => (
          <span key={value} style={{ top: y(value) + "%" }}>{value === 0 ? "0 ซม." : (value > 0 ? "+" : "−") + Math.abs(value)}</span>
        ))}
      </div>
      <div className="chart-plot" aria-hidden="true">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none">
          <rect x="0" y="0" width="100" height={y(0)} className="above-bank" />
          {missingBands.map(({ index, left, width }) => (
            <rect key={index} x={left} y="0" width={width} height="100"
              vectorEffect="non-scaling-stroke" className="missing-band" />
          ))}
          {ticks.map((value) => (
            <line key={value} x1="0" y1={y(value)} x2="100" y2={y(value)}
              vectorEffect="non-scaling-stroke" className={value === 0 ? "bank-line" : "grid-line"} />
          ))}
          {days.slice(1).map(({ index }) => (
            <line key={index} x1={x(index)} y1="0" x2={x(index)} y2="100"
              vectorEffect="non-scaling-stroke" className="grid-line" />
          ))}
          {points.map((pointString) => (
            <polyline key={pointString} points={pointString} vectorEffect="non-scaling-stroke" className="water-line" />
          ))}
          <line x1={x(selectedIndex)} y1="0" x2={x(selectedIndex)} y2="100"
            vectorEffect="non-scaling-stroke" className="selection-line" />
        </svg>
        <span className="bank-label" style={{ top: y(0) + "%" }}>ขอบตลิ่ง</span>
        {selectedLevel !== null && (
          <span className="chart-dot" style={{ left: x(selectedIndex) + "%", top: y(selectedLevel) + "%" }} />
        )}
        <div className="chart-dates">
          {days.map(({ index, label }) => (
            <span key={index} style={{ left: x(index) + "%" }}>{label}</span>
          ))}
        </div>
      </div>
    </div>
    {missingBands.length > 0 && <p className="chart-gap-note">ช่วงเส้นขาดคือชั่วโมงที่ไม่มีค่าระดับน้ำให้ใช้</p>}
    </>
  );
}

export function ReportBars({ timeline, selectedIndex }) {
  const max = Math.max(1, ...timeline.map((hour) => hour.total_reports));
  return (
    <div className="report-chart">
      <div className="report-bars" role="img" aria-label="แท่งเข้มแสดงรายงานที่เข้าข่ายน้ำท่วม ส่วนแท่งอ่อนแสดงรายงานทั้งหมด">
        {timeline.map((hour, index) => (
          <div key={hour.timestamp_bkk} className={index === selectedIndex ? "report-bar selected" : "report-bar"}
            title={hour.label_th + " น. · น้ำท่วม " + hour.flood_reports + " จาก " + hour.total_reports + " รายงาน"}>
            <div className="report-bar-total" style={{ height: (hour.total_reports / max) * 100 + "%" }} />
            <div className="report-bar-flood" style={{ height: (hour.flood_reports / max) * 100 + "%" }} />
          </div>
        ))}
      </div>
      <div className="report-legend">
        <span>แท่งสีเข้มคือรายงานที่เข้าข่ายน้ำท่วม</span>
        <span>ชั่วโมงที่สูงสุด {max} รายงาน</span>
      </div>
    </div>
  );
}
