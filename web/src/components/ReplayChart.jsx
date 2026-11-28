import React from "react";
import { Play, Pause, RotateCcw } from "lucide-react";

const CHART_W = 760;
const CHART_H = 210;
const PAD = { top: 20, right: 44, bottom: 28, left: 48 };
const PLOT_W = CHART_W - PAD.left - PAD.right;
const PLOT_H = CHART_H - PAD.top - PAD.bottom;

const FB_MAX = 150;
const FB_MIN = -80;

function yForFreeboard(fbCm) {
  const clamped = Math.max(FB_MIN, Math.min(FB_MAX, fbCm));
  return PAD.top + ((FB_MAX - clamped) / (FB_MAX - FB_MIN)) * PLOT_H;
}

export default function ReplayChart({
  replay,
  selectedIndex,
  onSelectIndex,
  isPlaying,
  onTogglePlay,
  onResetReplay,
  appMode,
}) {
  const timeline = replay.timeline;
  const n = timeline.length;
  const maxReports = Math.max(10, ...timeline.map((h) => h.total_reports));

  const xForIndex = (i) => PAD.left + (i / Math.max(1, n - 1)) * PLOT_W;
  const barW = Math.max(4, PLOT_W / n - 2);
  const zeroY = yForFreeboard(0);

  // Build SVG polyline segments (break on NO_DATA)
  const segments = [];
  let currentSeg = [];
  timeline.forEach((h, i) => {
    if (h.min_freeboard_cm !== null) {
      currentSeg.push(`${xForIndex(i).toFixed(1)},${yForFreeboard(h.min_freeboard_cm).toFixed(1)}`);
    } else if (currentSeg.length) {
      segments.push(currentSeg.join(" "));
      currentSeg = [];
    }
  });
  if (currentSeg.length) segments.push(currentSeg.join(" "));

  const activeHour = timeline[selectedIndex] || timeline[0];

  return (
    <section className="panel-card replay-panel">
      <div className="panel-header">
        <div>
          <span className="section-tag tag-real">กริดเต็ม 72 ชม. (เวลาไทย)</span>
          <h2>ไทม์ไลน์เหตุการณ์ 24–26 ก.ย. 2569 — ระดับน้ำตลิ่ง &amp; รายงาน Traffy</h2>
        </div>
        <div className="replay-controls">
          <button type="button" className="btn-secondary" onClick={onTogglePlay}>
            {isPlaying ? <Pause size={14} /> : <Play size={14} />}
            {isPlaying ? "หยุด" : "เล่น Replay"}
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => onSelectIndex(replay.peak_overflow_hour.index)}
            title="ข้ามไปยังชั่วโมงที่น้ำล้นตลิ่งสูงสุดในเหตุการณ์"
          >
            จุดล้นสูงสุด ({replay.peak_overflow_hour.label_th})
          </button>
          <button type="button" className="btn-ghost" onClick={onResetReplay} title="กลับชั่วโมงแรก">
            <RotateCcw size={14} />
          </button>
        </div>
      </div>

      {/* Daily rainfall strip (explicitly daily, no lag claim) */}
      <div className="daily-rain-strip">
        {replay.daily_summary.map((d) => (
          <div key={d.dt} className="rain-day-chip">
            <span>{d.dt}</span>
            <strong>ฝนรายวัน {d.rainfall_daily_mm !== null ? `${d.rainfall_daily_mm.toFixed(1)} มม.` : "—"}</strong>
          </div>
        ))}
      </div>

      {/* SVG Timeline Chart */}
      <div className="chart-container">
        <svg viewBox={`0 0 ${CHART_W} ${CHART_H}`} className="replay-svg" role="img" aria-label="กราฟระยะพ้นตลิ่งและรายงานน้ำท่วม 72 ชั่วโมง">
          {/* Overflow zone shading (< 0 cm) */}
          <rect
            x={PAD.left}
            y={zeroY}
            width={PLOT_W}
            height={PAD.top + PLOT_H - zeroY}
            fill="rgba(220, 38, 38, 0.08)"
          />

          {/* Horizontal grid lines at real tier thresholds */}
          {[100, 50, 0, -50].map((v) => {
            const y = yForFreeboard(v);
            return (
              <g key={v}>
                <line
                  x1={PAD.left}
                  y1={y}
                  x2={PAD.left + PLOT_W}
                  y2={y}
                  stroke={v === 0 ? "#dc2626" : "#334155"}
                  strokeDasharray={v === 0 ? "5 3" : "2 3"}
                  strokeWidth={v === 0 ? 1.5 : 0.8}
                />
                <text x={PAD.left - 6} y={y + 4} textAnchor="end" className="axis-label">
                  {v > 0 ? `+${v}` : v}
                </text>
              </g>
            );
          })}

          {/* Day dividers at index 24 and 48 */}
          {[0, 24, 48].map((idx) => {
            const x = xForIndex(idx);
            const dtLabel = timeline[idx]?.dt?.slice(5) || "";
            return (
              <g key={idx}>
                {idx > 0 && (
                  <line x1={x} y1={PAD.top} x2={x} y2={PAD.top + PLOT_H} stroke="#475569" strokeDasharray="3 3" />
                )}
                <text x={x + 4} y={CHART_H - 8} className="axis-label">
                  {dtLabel} 00:00
                </text>
              </g>
            );
          })}

          {/* NO_DATA hour highlight */}
          {timeline.map((h, i) =>
            h.data_status === "NO_DATA" ? (
              <rect
                key={`nd-${i}`}
                x={xForIndex(i) - barW / 2}
                y={PAD.top}
                width={barW + 2}
                height={PLOT_H}
                fill="rgba(100, 116, 139, 0.35)"
              />
            ) : null
          )}

          {/* Traffy flood report bars (bottom-aligned) */}
          {timeline.map((h, i) => {
            if (h.total_reports === 0) return null;
            const totalH = (h.total_reports / maxReports) * (PLOT_H * 0.45);
            const floodH = (h.flood_reports / maxReports) * (PLOT_H * 0.45);
            const x = xForIndex(i) - barW / 2;
            const baseY = PAD.top + PLOT_H;
            return (
              <g key={`bar-${i}`}>
                <rect x={x} y={baseY - totalH} width={barW} height={totalH} fill="rgba(148, 163, 184, 0.45)" />
                <rect x={x} y={baseY - floodH} width={barW} height={floodH} fill="rgba(56, 189, 248, 0.8)" />
              </g>
            );
          })}

          {/* Freeboard line */}
          {segments.map((pts, idx) => (
            <polyline
              key={idx}
              fill="none"
              stroke="#f8fafc"
              strokeWidth="2.2"
              points={pts}
            />
          ))}

          {/* Scrubber vertical cursor */}
          <line
            x1={xForIndex(selectedIndex)}
            y1={PAD.top}
            x2={xForIndex(selectedIndex)}
            y2={PAD.top + PLOT_H}
            stroke="#f59e0b"
            strokeWidth="2"
          />
          {activeHour?.min_freeboard_cm !== null && (
            <circle
              cx={xForIndex(selectedIndex)}
              cy={yForFreeboard(activeHour.min_freeboard_cm)}
              r="4.5"
              fill="#f59e0b"
              stroke="#0f172a"
              strokeWidth="1.5"
            />
          )}
        </svg>
      </div>

      {/* Scrubber Slider */}
      <div className="scrubber-row">
        <label htmlFor="replay-scrubber" className="scrubber-label">
          เวลาที่เลือก: <strong>{activeHour.label_th} น.</strong>{" "}
          <span className="muted-inline">
            (ชั่วโมงที่ {selectedIndex + 1}/{n}
            {appMode === "whatif" ? " — เลื่อนเพื่อกลับโหมด Replay" : ""})
          </span>
        </label>
        <input
          id="replay-scrubber"
          type="range"
          min={0}
          max={n - 1}
          step={1}
          value={selectedIndex}
          onChange={(e) => onSelectIndex(Number(e.target.value))}
          className="range-slider"
        />
        <div className="chart-legend">
          <span><i className="leg-line" /> ระยะพ้นตลิ่งต่ำสุด/ชม. (ซม.)</span>
          <span><i className="leg-zero" /> สันตลิ่ง (0 ซม.)</span>
          <span><i className="leg-bar-flood" /> รายงานน้ำท่วม Traffy</span>
          <span><i className="leg-bar-nodata" /> ขาดสัญญาณน้ำ (NO_TELEMETRY)</span>
        </div>
      </div>
    </section>
  );
}
