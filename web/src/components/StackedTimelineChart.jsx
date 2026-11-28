import React, { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import {
  formatRelativeBankShort,
  formatRoadDepthDisplay,
  freeboardToRelativeBankCm,
} from "../domain/waterLevel.js";

/**
 * Synchronized multi-row timeline chart:
 * - Row 1: Rain (W1: actual 07:00-07:00 hydrological-day blocks; W2: hourly r1h_mm)
 * - Row 2: Canal water level relative to bank (+ above / 0 at bank / - below) + missing band
 * - Row 3 (W2 only): Road sensors >= 10 cm (x of 6) with >= 20 cm ceiling indicator
 * - Row 4: Traffy Fondue flood reports vs total reports
 * Plus clickable milestones, Play/Pause (1x / 2x), and mobile sticky scrubber.
 */
export default function StackedTimelineChart({
  replay,
  selectedIndex,
  onSelectIndex,
  showPopnix = true,
  onTogglePopnix = null,
}) {
  const [isPlaying, setIsPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);

  const timeline = replay?.timeline || [];
  const total = timeline.length;
  const current = timeline[selectedIndex] || timeline[0];
  const hasRoad = Boolean(replay?.has_road_sensors);
  const popnixActive = hasRoad && showPopnix;
  const hasHourlyRain = Boolean(replay?.has_hourly_rain);

  // Stop playback when switching windows
  useEffect(() => {
    setIsPlaying(false);
  }, [replay?.window_id]);

  // Playback timer
  useEffect(() => {
    if (!isPlaying || total === 0) return undefined;
    const ms = speed === 2 ? 320 : 650;
    const timer = window.setInterval(() => {
      onSelectIndex((prev) => {
        if (prev >= total - 1) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, ms);
    return () => window.clearInterval(timer);
  }, [isPlaying, speed, total, onSelectIndex]);

  if (!total || !current) return null;

  // Canal Y scale (relativeBankCm: -120 to +80)
  const relVals = timeline
    .map((h) => freeboardToRelativeBankCm(h.min_freeboard_cm))
    .filter((v) => v !== null);
  const yMax = Math.max(40, Math.ceil((Math.max(...relVals, 20) + 12) / 20) * 20);
  const yMin = Math.min(-40, Math.floor((Math.min(...relVals, -40) - 12) / 20) * 20);
  const ySpan = yMax - yMin || 100;

  const plotW = 720;
  const xFor = (i) => (total <= 1 ? 0 : (i / (total - 1)) * plotW);
  const yForCanal = (rel, h = 112) => ((yMax - rel) / ySpan) * h;
  const bankY = yForCanal(0, 112);

  // Build canal polyline segments (split on NO_DATA)
  const canalSegments = [];
  let seg = [];
  timeline.forEach((h, i) => {
    const rel = freeboardToRelativeBankCm(h.min_freeboard_cm);
    if (rel === null) {
      if (seg.length) canalSegments.push(seg);
      seg = [];
    } else {
      seg.push(`${xFor(i).toFixed(1)},${yForCanal(rel, 112).toFixed(1)}`);
    }
  });
  if (seg.length) canalSegments.push(seg);

  const missingIndices = timeline
    .map((h, i) => (h.data_status === "NO_DATA" ? i : -1))
    .filter((i) => i >= 0);

  // Rain max
  const rainBuckets = replay.rain_buckets_07_07 || [];
  const maxRain = hasHourlyRain
    ? Math.max(10, ...timeline.map((h) => Number(h.r1h_mm || 0)))
    : Math.max(50, ...rainBuckets.map((b) => Number(b.rainfall_mm || 0)));

  // Reports max
  const maxReports = Math.max(5, ...timeline.map((h) => Number(h.total_reports || 0)));

  // Day tick marks (at hour === 0)
  const dayTicks = timeline
    .map((h, i) => ({ h, i }))
    .filter(({ h }) => h.hour === 0);

  const selX = xFor(selectedIndex);
  const colW = plotW / total;

  function handleSvgClick(event) {
    const rect = event.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    const idx = Math.round(ratio * (total - 1));
    onSelectIndex(idx);
  }

  return (
    <section className="timeline-card" aria-label="ไทม์ไลน์เหตุการณ์รายชั่วโมง">
      <div className="timeline-header">
        <div>
          <h2>ไทม์ไลน์รายชั่วโมง: {replay.window_label_th}</h2>
          <p className="subtle">
            คลิกบนกราฟ กดเล่น หรือเลื่อนแถบเวลาด้านล่าง — ระดับน้ำคลองและภาพบ้านจะเปลี่ยนตามชั่วโมงเดียวกัน
          </p>
        </div>
        <div className="play-controls">
          <button
            type="button"
            className="button button-primary"
            onClick={() => {
              if (selectedIndex >= total - 1) onSelectIndex(0);
              setIsPlaying((p) => !p);
            }}
          >
            {isPlaying ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
            {isPlaying ? "หยุดเล่น" : "เล่นไทม์ไลน์"}
          </button>
          <button
            type="button"
            className="button button-outline"
            aria-pressed={speed === 2}
            onClick={() => setSpeed((s) => (s === 1 ? 2 : 1))}
          >
            {speed}x
          </button>
        </div>
      </div>

      {/* Window 2: Toggle With vs Without POPNIX road sensors */}
      {hasRoad && onTogglePopnix && (
        <div className="popnix-toggle-bar" role="group" aria-label="เลือกแสดงสัญญาณจุดตรวจวัดบนถนน POPNIX">
          <span className="popnix-toggle-label">เปรียบเทียบแหล่งข้อมูลช่วงที่ 2:</span>
          <div className="segmented">
            <button
              type="button"
              className={showPopnix ? "active" : ""}
              onClick={() => onTogglePopnix(true)}
            >
              มี POPNIX (คลอง + จุดตรวจวัดบนถนน 6 จุด)
            </button>
            <button
              type="button"
              className={!showPopnix ? "active" : ""}
              onClick={() => onTogglePopnix(false)}
            >
              ไม่มี POPNIX (ดูระดับน้ำคลองอย่างเดียว)
            </button>
          </div>
        </div>
      )}

      {/* Clickable milestone chips */}
      {replay.milestones?.length > 0 && (
        <div className="milestone-row" role="group" aria-label="ช่วงเวลาสำคัญ">
          {replay.milestones.map((m) => (
            <button
              key={`${m.index}-${m.title_th}`}
              type="button"
              className={`milestone-chip${selectedIndex === m.index ? " active" : ""}`}
              onClick={() => {
                setIsPlaying(false);
                onSelectIndex(m.index);
              }}
            >
              <strong>{m.label_th}</strong>
              <span>{m.title_th}</span>
            </button>
          ))}
        </div>
      )}

      {/* Synchronized stacked tracks */}
      <div className="stacked-tracks">
        {/* Track 1: Rain */}
        <div className="track-block">
          <div className="track-label">
            <strong>{hasHourlyRain ? "1. ฝนรายชั่วโมง (มม.)" : "1. ฝนรายวันรอบ 07:00–07:00 (มม.)"}</strong>
            <span className="subtle">
              {hasHourlyRain
                ? `ชั่วโมงนี้: ${current.r1h_mm !== null ? `${current.r1h_mm} มม.` : "—"}`
                : `รอบ ${current.rain_bucket_label_th}: ${current.rainfall_daily_mm !== null ? `${Math.round(current.rainfall_daily_mm)} มม.` : "—"} (ไม่ใช้สรุปว่าฝนตกก่อนหรือหลังน้ำขึ้น)`}
            </span>
          </div>
          <svg
            className="track-svg"
            viewBox={`0 0 ${plotW} 54`}
            preserveAspectRatio="none"
            onClick={handleSvgClick}
            role="img"
            aria-label={hasHourlyRain ? "กราฟฝนรายชั่วโมง" : "กราฟฝนรายวันรอบ 07:00 ถึง 07:00"}
          >
            {hasHourlyRain
              ? timeline.map((h, i) => {
                  const v = Number(h.r1h_mm || 0);
                  const bh = (v / maxRain) * 46;
                  return (
                    <rect
                      key={i}
                      x={i * colW}
                      y={50 - bh}
                      width={Math.max(2, colW - 1)}
                      height={bh}
                      fill={i === selectedIndex ? "#a35a24" : "#6497b1"}
                    />
                  );
                })
              : rainBuckets.map((b) => {
                  const v = Number(b.rainfall_mm || 0);
                  const bh = Math.max(3, (v / maxRain) * 44);
                  const x0 = b.start_index * colW;
                  const w = Math.max(4, (b.end_index - b.start_index + 1) * colW - 2);
                  const isActive = current.rain_bucket_date === b.bucket_date;
                  return (
                    <g key={b.bucket_date}>
                      <rect
                        x={x0}
                        y={50 - bh}
                        width={w}
                        height={bh}
                        fill={isActive ? "#3b82a6" : "#a7c7d9"}
                        stroke="#ffffff"
                        strokeWidth="1"
                      />
                    </g>
                  );
                })}
            <line x1={selX} y1="0" x2={selX} y2="54" className="cursor-line" />
          </svg>
        </div>

        {/* Track 2: Canal Water Level relative to bank */}
        <div className="track-block">
          <div className="track-label">
            <strong>2. ระดับน้ำคลองบางบัว เทียบริมตลิ่ง (+ สูงกว่าตลิ่ง / − ต่ำกว่าตลิ่ง)</strong>
            <span className="subtle">ชั่วโมงนี้: {formatRelativeBankShort(current.min_freeboard_cm)}</span>
          </div>
          <svg
            className="track-svg track-svg-canal"
            viewBox={`0 0 ${plotW} 112`}
            preserveAspectRatio="none"
            onClick={handleSvgClick}
            role="img"
            aria-label="กราฟระดับน้ำคลองบางบัวเทียบกับแนวริมตลิ่ง"
          >
            {/* Overflow zone shading above bank (rel > 0) */}
            <rect x="0" y="0" width={plotW} height={Math.max(0, bankY)} fill="#fdf1e6" />
            {/* Highlight 37 hours where canal is below bank but POPNIX road sensors >= 10 cm */}
            {popnixActive &&
              timeline.map((h, i) => {
                const canalBelow = h.min_freeboard_cm !== null && h.min_freeboard_cm > 0;
                const roadWet10 = Number(h.road_sensors_wet_10cm_count || 0) >= 1;
                if (!canalBelow || !roadWet10) return null;
                return (
                  <rect
                    key={`blind-${i}`}
                    x={i * colW}
                    y={bankY}
                    width={Math.max(2, colW)}
                    height={112 - bankY}
                    fill="rgba(217, 119, 6, 0.16)"
                  />
                );
              })}
            {/* Missing telemetry bands */}
            {missingIndices.map((idx) => (
              <rect
                key={idx}
                x={Math.max(0, idx * colW - 2)}
                y="0"
                width={Math.max(8, colW + 4)}
                height="112"
                fill="#e2e8f0"
                stroke="#64748b"
                strokeDasharray="3 3"
              />
            ))}
            {/* Bank crest 0 cm dashed line */}
            <line x1="0" y1={bankY} x2={plotW} y2={bankY} stroke="#648272" strokeWidth="1.5" strokeDasharray="5 4" />
            {/* Canal line segments */}
            {canalSegments.map((pts, idx) => (
              <polyline
                key={idx}
                points={pts.join(" ")}
                fill="none"
                stroke="#165144"
                strokeWidth="2.5"
                vectorEffect="non-scaling-stroke"
              />
            ))}
            <line x1={selX} y1="0" x2={selX} y2="112" className="cursor-line" />
            {freeboardToRelativeBankCm(current.min_freeboard_cm) !== null && (
              <circle
                cx={selX}
                cy={yForCanal(freeboardToRelativeBankCm(current.min_freeboard_cm), 112)}
                r="5"
                fill="#a35a24"
                stroke="#ffffff"
                strokeWidth="2"
              />
            )}
          </svg>
          <div className="canal-axis-hints">
            <span>+{yMax} ซม. (สูงกว่าตลิ่ง)</span>
            <span>0 ซม. = แนวริมตลิ่ง</span>
            <span>{yMin} ซม. (ต่ำกว่าตลิ่ง)</span>
          </div>
        </div>

        {/* Track 3 (Window 2 only): Road sensors >= 10 cm or disabled banner */}
        {hasRoad && (
          popnixActive ? (
            <div className="track-block">
              <div className="track-label">
                <strong>3. จุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม. (จาก 6 จุด)</strong>
                <span className="subtle">
                  ชั่วโมงนี้: {current.road_sensors_wet_10cm_count} จาก 6 จุด
                  {current.max_road_depth_cm > 0 ? ` · สูงสุด ${formatRoadDepthDisplay(current)}` : ""}
                  {" · แถบสีส้มอ่อนบนกราฟคลอง = ช่วงที่น้ำในคลองยังไม่ล้นแต่บนถนนมีน้ำขัง"}
                </span>
              </div>
              <svg
                className="track-svg"
                viewBox={`0 0 ${plotW} 50`}
                preserveAspectRatio="none"
                onClick={handleSvgClick}
                role="img"
                aria-label="กราฟจำนวนจุดตรวจวัดบนถนนที่พบน้ำตั้งแต่ 10 เซนติเมตรขึ้นไป"
              >
                {timeline.map((h, i) => {
                  const n10 = Number(h.road_sensors_wet_10cm_count || 0);
                  const bh = (n10 / 6) * 44;
                  const isCensored = Boolean(h.road_depth_censored);
                  return (
                    <rect
                      key={i}
                      x={i * colW}
                      y={48 - bh}
                      width={Math.max(2, colW - 1)}
                      height={bh}
                      fill={i === selectedIndex ? "#a35a24" : isCensored ? "#c2410c" : "#d97706"}
                    />
                  );
                })}
                <line x1={selX} y1="0" x2={selX} y2="50" className="cursor-line" />
              </svg>
            </div>
          ) : (
            <div className="popnix-off-banner" role="note">
              <strong>ปิดสัญญาณจุดตรวจวัดบนถนน POPNIX อยู่:</strong>{" "}
              <span>
                แสดงเฉพาะระดับน้ำคลองบางบัว — ลองกดเล่นผ่านวันที่ 1 ต.ค. บ่าย–3 ต.ค. จะเห็นว่าระดับน้ำคลองอยู่ต่ำกว่าแนว 0 ซม. ตลอดช่วง
              </span>
            </div>
          )
        )}

        {/* Track 4: Traffy Fondue flood reports */}
        <div className="track-block">
          <div className="track-label">
            <strong>{hasRoad ? "4." : "3."} เรื่องแจ้งน้ำท่วมในแอป Traffy Fondue (เรื่อง/ชม.)</strong>
            <span className="subtle">
              ชั่วโมงนี้: น้ำท่วม {current.flood_reports} จากทั้งหมด {current.total_reports} เรื่อง
            </span>
          </div>
          <svg
            className="track-svg"
            viewBox={`0 0 ${plotW} 48`}
            preserveAspectRatio="none"
            onClick={handleSvgClick}
            role="img"
            aria-label="กราฟจำนวนเรื่องแจ้งน้ำท่วมในแอป Traffy Fondue รายชั่วโมง"
          >
            {timeline.map((h, i) => {
              const totH = (Number(h.total_reports || 0) / maxReports) * 42;
              const flH = (Number(h.flood_reports || 0) / maxReports) * 42;
              return (
                <g key={i}>
                  <rect
                    x={i * colW}
                    y={46 - totH}
                    width={Math.max(2, colW - 1)}
                    height={totH}
                    fill="#cbd8cf"
                  />
                  <rect
                    x={i * colW}
                    y={46 - flH}
                    width={Math.max(2, colW - 1)}
                    height={flH}
                    fill={i === selectedIndex ? "#a35a24" : "#247a66"}
                  />
                </g>
              );
            })}
            <line x1={selX} y1="0" x2={selX} y2="48" className="cursor-line" />
          </svg>
        </div>

        {/* Shared day axis */}
        <div className="day-axis" aria-hidden="true">
          {dayTicks.map(({ h, i }) => (
            <span key={h.dt} style={{ left: `${(i / Math.max(1, total - 1)) * 100}%` }}>
              {h.label_th.replace(" 00:00", "")}
            </span>
          ))}
        </div>
      </div>

      {/* Scrubber bar (becomes sticky at bottom on mobile) */}
      <div className="scrubber-bar">
        <div className="scrubber-meta">
          <label htmlFor="timeline-slider">
            เวลาที่เลือก: <strong>{current.label_th}</strong>
          </label>
          <span className="subtle">ชั่วโมงที่ {selectedIndex + 1} / {total}</span>
        </div>
        <div className="time-stepper">
          <button
            type="button"
            className="button button-outline step-button"
            aria-label="ชั่วโมงก่อนหน้า"
            disabled={selectedIndex <= 0}
            onClick={() => {
              setIsPlaying(false);
              onSelectIndex((i) => Math.max(0, i - 1));
            }}
          >
            <ChevronLeft size={18} aria-hidden="true" />
          </button>
          <input
            id="timeline-slider"
            type="range"
            min={0}
            max={total - 1}
            step={1}
            value={selectedIndex}
            onChange={(e) => {
              setIsPlaying(false);
              onSelectIndex(Number(e.target.value));
            }}
          />
          <button
            type="button"
            className="button button-outline step-button"
            aria-label="ชั่วโมงถัดไป"
            disabled={selectedIndex >= total - 1}
            onClick={() => {
              setIsPlaying(false);
              onSelectIndex((i) => Math.min(total - 1, i + 1));
            }}
          >
            <ChevronRight size={18} aria-hidden="true" />
          </button>
        </div>
      </div>
    </section>
  );
}
