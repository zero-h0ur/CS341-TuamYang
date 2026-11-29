import React, { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Box, CalendarDays, Layers } from "lucide-react";
import { loadMonthData, loadMonthlyIndex } from "./services/dataLoader.js";
import StackedTimelineChart from "./components/StackedTimelineChart.jsx";
import House2DCrossSection from "./components/House2DCrossSection.jsx";
import MiniContextMap from "./components/MiniContextMap.jsx";
import {
  formatRelativeBankLevel,
  formatRoadSensorSummary,
} from "./domain/waterLevel.js";
import { evaluateHypotheticalHouse } from "./domain/damageModel.js";
import { classifyTierFromMeta } from "./domain/riskEvaluator.js";
import { classifyRoadHour, formatAge, hoursSince, weekdayOf } from "./domain/latestStatus.js";
import LevelGuide from "./components/LevelGuide.jsx";

const WEEKDAYS_TH = ["อา", "จ", "อ", "พ", "พฤ", "ศ", "ส"];

const House3DViewport = lazy(() => import("./components/House3DViewport.jsx"));

function shouldPrefer2DByDefault() {
  if (typeof window === "undefined") return false;
  const isNarrow = window.matchMedia?.("(max-width: 767px)")?.matches;
  const prefersReduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  return Boolean(isNarrow || prefersReduced);
}

/**
 * Tab 3: Monthly Rolling Archive (ติดตามรายเดือน)
 * Level 1: Daily overview for each month (dynamically listed from monthly/index.json)
 *          + per-source completeness badges + explicit "ยังไม่มีข้อมูล Traffy" when traffy_available === false.
 * Level 2: Clicking any day drills into 24h (or 72h) hourly timeline + 3D/2D house + POPNIX toggle.
 */
export default function MonthlyPage({ bundle, initialDate = null, initialHour = null }) {
  const [indexDoc, setIndexDoc] = useState(null);
  const [selectedMonthId, setSelectedMonthId] = useState(null);
  const [monthDoc, setMonthDoc] = useState(null);
  const [selectedDate, setSelectedDate] = useState(null);
  const [spanDays, setSpanDays] = useState(1); // 1 = 24h selected day, 3 = 72h centered
  const [selectedHourIdx, setSelectedHourIdx] = useState(0);
  const [showPopnix, setShowPopnix] = useState(true);
  const [floorAboveBankCm, setFloorAboveBankCm] = useState(20);
  const [use3D, setUse3D] = useState(() => !shouldPrefer2DByDefault());
  const [loadError, setLoadError] = useState(false);
  const pendingHourRef = useRef(null);
  const indexDocRef = useRef(null);

  // Load monthly/index.json once
  useEffect(() => {
    let active = true;
    loadMonthlyIndex().then(
      (doc) => {
        if (!active) return;
        indexDocRef.current = doc;
        setIndexDoc(doc);
        const requested = initialDate ? initialDate.slice(0, 7) : null;
        const hasRequested = requested && doc.months?.some((m) => m.id === requested);
        setSelectedMonthId(hasRequested ? requested : doc.default_month_id || doc.months?.[0]?.id || null);
      },
      () => {
        if (active) setLoadError(true);
      }
    );
    return () => { active = false; };
  }, []);

  // Lazy-load monthly/YYYY-MM.json when selectedMonthId changes
  useEffect(() => {
    if (!selectedMonthId) return undefined;
    let active = true;
    setMonthDoc(null);
    loadMonthData(selectedMonthId).then(
      (doc) => {
        if (!active) return;
        setMonthDoc(doc);
        const days = (doc.daily_summary || []).map((d) => d.dt);
        const lastHour = doc.timeline?.[doc.timeline.length - 1] || null;
        let defaultDay;
        if (initialDate && days.includes(initialDate)) {
          // Deep link from the home status panel (#/monthly?date=...&hour=...)
          defaultDay = initialDate;
          if (initialHour !== null) pendingHourRef.current = { dt: initialDate, hour: initialHour };
        } else if (lastHour && indexDocRef.current?.latest_hour_bkk?.startsWith(lastHour.dt)) {
          // Latest month: open on the newest day and hour
          defaultDay = lastHour.dt;
          pendingHourRef.current = { dt: lastHour.dt, hour: lastHour.hour };
        } else {
          defaultDay = doc.highlight_days?.[0]?.dt || days[days.length - 1] || null;
        }
        setSelectedDate(defaultDay);
        setSelectedHourIdx(0);
      },
      () => {
        if (active) setLoadError(true);
      }
    );
    return () => { active = false; };
  }, [selectedMonthId]);

  // Slice 24h or 72h window around selectedDate for StackedTimelineChart
  const drillReplay = useMemo(() => {
    if (!monthDoc?.timeline?.length || !selectedDate) return null;
    const allDays = monthDoc.daily_summary.map((d) => d.dt);
    const dayPos = allDays.indexOf(selectedDate);
    if (dayPos < 0) return null;

    const targetDates =
      spanDays === 3
        ? new Set(allDays.slice(Math.max(0, dayPos - 1), Math.min(allDays.length, dayPos + 2)))
        : new Set([selectedDate]);

    const sliced = monthDoc.timeline
      .filter((h) => targetDates.has(h.dt))
      .map((h, i) => ({ ...h, index: i }));

    if (!sliced.length) return null;
    const dayInfo = monthDoc.daily_summary[dayPos];
    return {
      window_id: `monthly-${monthDoc.month_id}-${selectedDate}-${spanDays}d`,
      window_label_th:
        spanDays === 3
          ? `รอบ 3 วัน (ศูนย์กลาง ${dayInfo.label_th})`
          : `รายชั่วโมงวันที่ ${dayInfo.label_th} (${monthDoc.full_label_th})`,
      has_road_sensors: true,
      has_hourly_rain: true,
      milestones: [],
      timeline: sliced,
    };
  }, [monthDoc, selectedDate, spanDays]);

  // Reset selected hour to pending target hour (if jumped) or peak road/canal hour when day/span changes
  useEffect(() => {
    if (!drillReplay?.timeline?.length) return;
    if (pendingHourRef.current !== null) {
      const target = pendingHourRef.current;
      pendingHourRef.current = null;
      const matchIdx = drillReplay.timeline.findIndex(
        (h) => h.dt === target.dt && h.hour === target.hour
      );
      if (matchIdx >= 0) {
        setSelectedHourIdx(matchIdx);
        return;
      }
    }
    const peakRoad = drillReplay.timeline.findIndex((h) => Number(h.road_sensors_wet_10cm_count || 0) >= 1);
    setSelectedHourIdx(peakRoad >= 0 ? peakRoad : 12 < drillReplay.timeline.length ? 12 : 0);
  }, [drillReplay?.window_id]);

  const hourRow = drillReplay?.timeline?.[selectedHourIdx] || drillReplay?.timeline?.[0] || null;

  const tier = useMemo(
    () =>
      hourRow
        ? classifyTierFromMeta(hourRow.min_freeboard_cm, bundle.meta.risk_tiers, hourRow.data_status)
        : null,
    [hourRow, bundle.meta.risk_tiers]
  );

  const houseEval = useMemo(
    () =>
      hourRow
        ? evaluateHypotheticalHouse({
            freeboardCm: hourRow.min_freeboard_cm,
            floorAboveBankCm,
            dataStatus: hourRow.data_status,
          })
        : { active: false, waterDepthInHouseCm: null, assets: [], readinessNotes: [] },
    [hourRow, floorAboveBankCm]
  );

  if (loadError) {
    return (
      <section className="page-state">
        <h1>เปิดข้อมูลรายเดือนไม่ได้</h1>
        <p className="subtle">ตรวจสอบว่าไฟล์ monthly/index.json ถูก export แล้ว</p>
      </section>
    );
  }

  if (!indexDoc) {
    return <p className="page-state" role="status">กำลังโหลดดัชนีข้อมูลรายเดือน…</p>;
  }

  const activeMonthMeta = indexDoc.months.find((m) => m.id === selectedMonthId);
  const ageLabel = formatAge(hoursSince(indexDoc.latest_hour_bkk));
  const latestDt = (indexDoc.latest_hour_bkk || "").slice(0, 10);
  const leadingBlanks = monthDoc?.daily_summary?.length ? weekdayOf(monthDoc.daily_summary[0].dt) : 0;
  const selectedDayObj = monthDoc?.daily_summary?.find((d) => d.dt === selectedDate);

  return (
    <article className="inner-page monthly-page">
      <header className="page-heading">
        <h1>ติดตามรายเดือน</h1>
        <p>
          สรุปรายวันของแขวงอนุสาวรีย์ เขตบางเขน จากข้อมูลที่ระบบเก็บไว้ทุกวัน
          เลือกวันเพื่อดูกราฟรายชั่วโมงและฉากบ้านตัวอย่าง
        </p>

        {/* Dynamic Month Selector Pills */}
        <div className="month-pills" role="tablist" aria-label="เลือกเดือนที่ต้องการดู">
          {indexDoc.months.map((m) => (
            <button
              key={m.id}
              type="button"
              role="tab"
              aria-selected={selectedMonthId === m.id}
              className={`window-tab${selectedMonthId === m.id ? " active" : ""}`}
              onClick={() => setSelectedMonthId(m.id)}
            >
              <strong>{m.full_label_th}</strong>
              <span>
                {m.total_days} วัน · คลองล้น {m.summary.overflow_hours} ชม. · ถนน ≥ 10 ซม. {m.summary.road_10cm_hours} ชม.
              </span>
            </button>
          ))}
        </div>
      </header>

      {/* Data Freshness & Per-Source Completeness Bar */}
      {activeMonthMeta && (
        <section className="completeness-bar" aria-label="สถานะความครบถ้วนของข้อมูลแต่ละแหล่ง">
          <span>
            <strong>ข้อมูลล่าสุดถึง:</strong> {indexDoc.latest_label_th} น.
            {ageLabel && <> ({ageLabel})</>}
          </span>
          <span>น้ำคลอง: <strong>{activeMonthMeta.completeness.canal_pct}%</strong> ของชั่วโมง</span>
          <span>ถนน: <strong>{activeMonthMeta.completeness.road_pct}%</strong></span>
          <span>ฝนรายชั่วโมง: <strong>{activeMonthMeta.completeness.rain_pct}%</strong></span>
          <span>
            Traffy Fondue:{" "}
            <strong>
              {activeMonthMeta.completeness.traffy_days_available}/{activeMonthMeta.total_days} วัน
            </strong>{" "}
            <small className="subtle">(ไม่บังคับครบ)</small>
          </span>
          <span className="subtle">อัปเดตวันละครั้ง ไม่ใช่เรียลไทม์</span>
        </section>
      )}

      <LevelGuide
        meta={bundle.meta}
        currentTierId={tier?.id || null}
        currentRoadBand={hourRow ? classifyRoadHour(hourRow, bundle.meta.road_flood_definition) : null}
      />

      {/* Level 1: Daily Overview Grid */}
      {!monthDoc ? (
        <p className="page-state" role="status">กำลังโหลดข้อมูลเดือน {activeMonthMeta?.label_th}…</p>
      ) : (
        <>
          <section className="monthly-overview-card" aria-labelledby="monthly-daily-heading">
            <div className="timeline-header">
              <div>
                <h2 id="monthly-daily-heading">
                  <CalendarDays size={18} aria-hidden="true" style={{ verticalAlign: "-3px", marginRight: "6px" }} />
                  ภาพรวมรายวัน — {monthDoc.full_label_th}
                </h2>
                <p className="subtle">
                  เลือกวันเพื่อดูรายชั่วโมงด้านล่าง · สีส้ม = ถนนพบน้ำ ≥ 10 ซม. · สีแดง = น้ำคลองล้นตลิ่ง
                </p>
              </div>
            </div>

            {/* Highlight Event Day Chips */}
            {monthDoc.highlight_days?.length > 0 && (
              <div className="milestone-row" role="group" aria-label="วันที่เกิดเหตุการณ์เด่นในเดือนนี้">
                {monthDoc.highlight_days.map((d) => (
                  <button
                    key={d.dt}
                    type="button"
                    className={`milestone-chip${selectedDate === d.dt ? " active" : ""}`}
                    onClick={() => setSelectedDate(d.dt)}
                  >
                    <strong>{d.label_th}</strong>
                    <span>
                      {d.hours_overflow > 0 ? `คลองล้น ${d.hours_overflow} ชม. · ` : ""}
                      ถนน ≥ 10 ซม. ({d.hours_road_10cm} ชม.)
                    </span>
                  </button>
                ))}
              </div>
            )}

            {/* Calendar laid out by weekday (Sunday first) */}
            <div className="daily-weekdays" aria-hidden="true">
              {WEEKDAYS_TH.map((w) => <span key={w}>{w}</span>)}
            </div>
            <div className="daily-grid" role="list" aria-label={`ปฏิทินสรุปรายวัน ${monthDoc.full_label_th}`}>
              {Array.from({ length: leadingBlanks }, (_, i) => (
                <span key={`blank-${i}`} className="day-blank" aria-hidden="true" />
              ))}
              {monthDoc.daily_summary.map((d) => {
                const isSelected = d.dt === selectedDate;
                const isLatest = d.dt === latestDt;
                const hasOv = d.hours_overflow > 0;
                const hasRoad10 = d.hours_road_10cm > 0;
                const dayNum = Number(d.dt.slice(8, 10));
                const eventText = hasOv
                  ? `คลองล้น ${d.hours_overflow} ชม.`
                  : hasRoad10
                    ? `ถนน ≥ 10 ซม. ${d.hours_road_10cm} ชม.`
                    : null;
                const traffyText = d.traffy_available
                  ? `แจ้งน้ำท่วม ${d.flood_reports} จาก ${d.total_reports} เรื่อง`
                  : "ยังไม่มีข้อมูล Traffy";
                return (
                  <button
                    key={d.dt}
                    type="button"
                    role="listitem"
                    className={`day-tile${isSelected ? " selected" : ""}${hasOv ? " has-overflow" : hasRoad10 ? " has-road" : ""}`}
                    onClick={() => setSelectedDate(d.dt)}
                    aria-pressed={isSelected}
                    aria-label={`${d.label_th}${isLatest ? " (ล่าสุด)" : ""}: ${eventText || "ไม่มีเหตุการณ์"} · ฝน ${d.rainfall_sum_r1h_mm} มม. · ${traffyText}`}
                  >
                    <div className="day-tile-head">
                      <strong>{dayNum}</strong>
                      {isLatest && <span className="day-latest">ล่าสุด</span>}
                    </div>
                    {eventText && <span className={`day-event${hasOv ? " is-overflow" : ""}`}>{eventText}</span>}
                    <div className="day-tile-meta">
                      <span>ฝน {d.rainfall_sum_r1h_mm} มม.</span>
                      <span>{d.traffy_available ? `แจ้งน้ำท่วม ${d.flood_reports}` : "ยังไม่มีข้อมูล Traffy"}</span>
                    </div>
                    <span className="day-dot" aria-hidden="true" />
                  </button>
                );
              })}
            </div>
          </section>

          {/* Level 2: Hourly Drill-down reusing StackedTimelineChart + 3D/2D Scene */}
          {drillReplay && hourRow && (
            <section className="monthly-drilldown" id="monthly-drilldown-section" aria-label="เจาะดูข้อมูลรายชั่วโมง">
              <div className="drilldown-toolbar">
                <div>
                  <h2>เจาะดูรายชั่วโมง: {selectedDayObj?.label_th}</h2>
                  <p className="subtle">
                    {selectedDayObj?.traffy_available
                      ? `เรื่องแจ้งในแอปวันนี้: น้ำท่วม ${selectedDayObj.flood_reports} จาก ${selectedDayObj.total_reports} เรื่อง`
                      : "วันนี้ยังไม่มีข้อมูล Traffy Fondue (แสดงเฉพาะระดับน้ำคลอง ฝน และจุดตรวจวัดบนถนน)"}
                  </p>
                </div>
                <div className="segmented" role="group" aria-label="ช่วงเวลาที่แสดงบนกราฟรายชั่วโมง">
                  <button
                    type="button"
                    className={spanDays === 1 ? "active" : ""}
                    onClick={() => setSpanDays(1)}
                  >
                    เฉพาะวันนี้ (24 ชม.)
                  </button>
                  <button
                    type="button"
                    className={spanDays === 3 ? "active" : ""}
                    onClick={() => setSpanDays(3)}
                  >
                    รอบ 3 วัน (72 ชม.)
                  </button>
                </div>
              </div>

              <StackedTimelineChart
                replay={drillReplay}
                selectedIndex={selectedHourIdx}
                onSelectIndex={setSelectedHourIdx}
                showPopnix={showPopnix}
                onTogglePopnix={setShowPopnix}
              />

              {/* Hourly facts strip */}
              <div className="hour-facts-grid">
                <div className="fact-box">
                  <span className="fact-label">ระดับน้ำคลองบางบัว ({hourRow.label_th})</span>
                  <strong>{formatRelativeBankLevel(hourRow.min_freeboard_cm)}</strong>
                  <span className="subtle">สถานะ: {tier?.label_th || "—"} · {bundle.station.location_note}</span>
                </div>
                <div className="fact-box">
                  <span className="fact-label">ฝนรายชั่วโมง (POPNIX)</span>
                  <strong>{hourRow.r1h_mm !== null ? `${hourRow.r1h_mm} มม.` : "—"}</strong>
                  <span className="subtle">สะสม 3 ชม.: {hourRow.r3h_mm !== null ? `${hourRow.r3h_mm} มม.` : "—"}</span>
                </div>
                <div className="fact-box">
                  <span className="fact-label">เรื่องแจ้งในแอป Traffy Fondue</span>
                  <strong>
                    {hourRow.traffy_available === false
                      ? "ยังไม่มีข้อมูล Traffy"
                      : `${hourRow.flood_reports} จาก ${hourRow.total_reports} เรื่อง`}
                  </strong>
                  <span className="subtle">
                    {hourRow.traffy_available === false
                      ? "ยังไม่มีไฟล์ข้อมูล Traffy ของวันนี้ (ไม่ถือว่าเป็น 0)"
                      : hourRow.total_reports === 0
                        ? "ไม่มีเรื่องแจ้งเข้ามาในชั่วโมงนี้"
                        : `เกี่ยวกับน้ำท่วม ${hourRow.flood_reports} เรื่อง`}
                  </span>
                </div>
                {showPopnix && (
                  <div className="fact-box fact-box-road">
                    <span className="fact-label">จุดตรวจวัดบนถนนจริง (POPNIX 6 จุด)</span>
                    <strong>{formatRoadSensorSummary(hourRow, 6)}</strong>
                    <span className="subtle">
                      {hourRow.wet_sensor_codes?.length
                        ? `จุดที่พบน้ำ: ${hourRow.wet_sensor_codes.join(", ")}`
                        : "ไม่พบจุดที่มีน้ำขังในชั่วโมงนี้"}
                    </span>
                  </div>
                )}
              </div>

              {/* Reused 3D / 2D House Viewer */}
              <div className="house-section-header">
                <div>
                  <h3>บ้านตัวอย่างสมมติและถนนในแขวง ({hourRow.label_th})</h3>
                  <p className="subtle">บ้านตัวอย่างสมมติ ไม่ใช่ระดับพื้นบ้านจริงรายหลัง</p>
                </div>
                <button
                  type="button"
                  className="button button-outline"
                  onClick={() => setUse3D((v) => !v)}
                >
                  {use3D ? <Layers size={16} aria-hidden="true" /> : <Box size={16} aria-hidden="true" />}
                  {use3D ? "ดูภาพตัดขวาง 2D" : "เปิดดูแบบ 3D"}
                </button>
              </div>

              <div className="simulation-layout">
                <div className="house-viewport-wrap">
                  {use3D ? (
                    <Suspense fallback={<p className="page-state" role="status">กำลังโหลดฉาก 3D…</p>}>
                      <House3DViewport
                        freeboardCm={hourRow.min_freeboard_cm}
                        floorAboveBankCm={floorAboveBankCm}
                        rainVisualMmHr={Math.min(120, Number(hourRow.r1h_mm || 0) * 3)}
                        houseEval={houseEval}
                        dataStatus={hourRow.data_status}
                        activeFixture={null}
                        showRoadWater={showPopnix}
                        roadDepthCm={showPopnix ? Number(hourRow.max_road_depth_cm || 0) : 0}
                        roadDepthCensored={Boolean(showPopnix && hourRow.road_depth_censored)}
                      />
                    </Suspense>
                  ) : (
                    <House2DCrossSection
                      freeboardCm={hourRow.min_freeboard_cm}
                      floorAboveBankCm={floorAboveBankCm}
                      houseEval={houseEval}
                      dataStatus={hourRow.data_status}
                      activeFixture={null}
                      roadHourRow={showPopnix ? hourRow : null}
                    />
                  )}
                </div>

                <aside className="model-controls">
                  <div className="model-result">
                    <span className="fact-label">น้ำบนพื้นบ้านตัวอย่าง (จากระดับน้ำคลอง)</span>
                    <div className="model-depth">
                      <strong>
                        {!houseEval.active ? "งดคำนวณ" : `${Math.round(houseEval.waterDepthInHouseCm)} ซม.`}
                      </strong>
                    </div>
                    <p className="subtle">
                      {!houseEval.active
                        ? "ไม่มีข้อมูลระดับน้ำในชั่วโมงนี้ จึงไม่เดาค่า"
                        : houseEval.readinessNotes[0]}
                    </p>
                    {showPopnix &&
                      hourRow.min_freeboard_cm !== null &&
                      hourRow.min_freeboard_cm > 0 &&
                      Number(hourRow.road_sensors_wet_10cm_count || 0) >= 1 && (
                        <div className="road-context-alert" role="status">
                          <strong>น้ำในคลองยังไม่ล้น แต่บนถนนมีน้ำขัง (≥ 10 ซม.):</strong>{" "}
                          <span>{formatRoadSensorSummary(hourRow, 6)}</span>
                        </div>
                      )}
                  </div>

                  <div className="model-slider">
                    <label htmlFor="monthly-floor-slider">ความสูงพื้นบ้านสมมติเทียบริมตลิ่ง</label>
                    <span className="slider-value">
                      {floorAboveBankCm > 0 ? `+${floorAboveBankCm} ซม.` : `${floorAboveBankCm} ซม.`}
                    </span>
                    <input
                      id="monthly-floor-slider"
                      type="range"
                      min={-20}
                      max={80}
                      step={5}
                      value={floorAboveBankCm}
                      onChange={(e) => setFloorAboveBankCm(Number(e.target.value))}
                    />
                    <div className="range-ends">
                      <span>ต่ำกว่าตลิ่ง 20 ซม.</span>
                      <span>สูงกว่าตลิ่ง 80 ซม.</span>
                    </div>
                  </div>

                  <details className="disclosure" open>
                    <summary>ผลกระทบต่อของในชั้น 1 (บ้านตัวอย่างสมมติ)</summary>
                    <ul className="asset-list">
                      {houseEval.assets.map((a) => (
                        <li key={a.id}>
                          <div>
                            <strong>{a.nameTh}</strong>
                            <span>{a.heightLabelTh}</span>
                          </div>
                          <strong className={`asset-status status-${a.status}`}>
                            {a.status === "submerged"
                              ? "ถึงระดับน้ำ"
                              : a.status === "at_risk"
                                ? "น้ำใกล้ถึง"
                                : a.status === "safe"
                                  ? "ยังไม่ถึง"
                                  : "—"}
                          </strong>
                        </li>
                      ))}
                    </ul>
                  </details>
                </aside>
              </div>
            </section>
          )}

          {/* Monthly Hypothetical House Impact Summary */}
          {monthDoc.monthly_house_impact && (
            <section className="monthly-overview-card" aria-labelledby="monthly-impact-heading">
              <div className="timeline-header">
                <div>
                  <div className="card-kicker">ประเมินจากบ้านตัวอย่างสมมติริมคลอง (ไม่ใช่ผลสำรวจความเสียหายจริงรายหลัง)</div>
                  <h2 id="monthly-impact-heading">
                    สรุปผลกระทบเมื่อน้ำคลองล้นตลิ่ง — {monthDoc.full_label_th}
                  </h2>
                </div>
                {monthDoc.monthly_house_impact.peak_canal_hour && monthDoc.monthly_house_impact.overflow_hours > 0 && (
                  <button
                    type="button"
                    className="button button-outline"
                    onClick={() => {
                      const pk = monthDoc.monthly_house_impact.peak_canal_hour;
                      if (selectedDate === pk.dt && spanDays === 1 && drillReplay?.timeline) {
                        const idx = drillReplay.timeline.findIndex(
                          (h) => h.dt === pk.dt && h.hour === pk.hour
                        );
                        if (idx >= 0) setSelectedHourIdx(idx);
                      } else {
                        pendingHourRef.current = { dt: pk.dt, hour: pk.hour };
                        setSelectedDate(pk.dt);
                        setSpanDays(1);
                      }
                      document
                        .getElementById("monthly-drilldown-section")
                        ?.scrollIntoView({ behavior: "smooth", block: "start" });
                    }}
                  >
                    ไปดูชั่วโมงน้ำสูงสุด ({monthDoc.monthly_house_impact.peak_canal_hour.label_th})
                  </button>
                )}
              </div>

              {monthDoc.monthly_house_impact.overflow_hours === 0 ? (
                <div className="callout-note" style={{ marginBottom: 0 }}>
                  <strong>เดือนนี้ไม่มีชั่วโมงที่น้ำคลองล้นขอบตลิ่ง:</strong>{" "}
                  <span>
                    ระดับน้ำคลองบางบัวสูงสุดอยู่ที่{" "}
                    {monthDoc.monthly_house_impact.peak_canal_hour?.label_th || "—"} (
                    ต่ำกว่าขอบตลิ่ง {Math.abs(monthDoc.monthly_house_impact.peak_canal_hour?.relative_bank_cm ?? 0)} ซม.)
                    จึงไม่พบชั่วโมงที่น้ำคลองเข้าบ้านตัวอย่างริมคลอง — พบเฉพาะจุดตรวจวัดบนถนนมีน้ำขัง ≥ 10 ซม. รวม{" "}
                    {monthDoc.monthly_house_impact.road_10cm_hours} ชั่วโมง
                  </span>
                </div>
              ) : (
                <>
                  <p className="subtle" style={{ marginBottom: "12px" }}>
                    ในเดือน{monthDoc.full_label_th} น้ำคลองบางบัวล้นขอบตลิ่งรวม{" "}
                    <strong>{monthDoc.monthly_house_impact.overflow_hours} ชั่วโมง</strong> สูงสุดที่{" "}
                    <strong>
                      {monthDoc.monthly_house_impact.peak_canal_hour?.label_th} (+{monthDoc.monthly_house_impact.peak_canal_hour?.relative_bank_cm} ซม. เหนือขอบตลิ่ง)
                    </strong>{" "}
                    ตารางด้านล่างสรุปว่าบ้านตัวอย่างริมคลองแต่ละความสูงพื้นจะได้รับผลกระทบระดับใด:
                  </p>
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>ลักษณะบ้านตัวอย่างริมคลอง</th>
                          <th>ช่วงเวลาที่น้ำคลองเข้าบ้าน</th>
                          <th>ลึกสุดในชั้น 1</th>
                          <th>ของในชั้น 1 ที่ถึง/ใกล้ระดับน้ำ (สมมติ)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {monthDoc.monthly_house_impact.house_profiles.map((p) => (
                          <tr key={p.floor_above_bank_cm}>
                            <th>{p.label_th}</th>
                            <td>
                              {p.hours_entered > 0
                                ? `${p.first_label_th} – ${p.last_label_th} (${p.hours_entered} ชม.)`
                                : "น้ำคลองยังไม่ถึงระดับพื้นชั้น 1"}
                            </td>
                            <td>
                              <strong>{p.hours_entered > 0 ? `~${p.max_depth_in_house_cm} ซม.` : "0 ซม."}</strong>
                            </td>
                            <td style={{ whiteSpace: "normal" }}>
                              {p.items_reached.length === 0 && p.items_at_risk.length === 0 ? (
                                <span className="subtle">ยังไม่ถึงระดับของใช้ในชั้น 1</span>
                              ) : (
                                <>
                                  {p.items_reached.length > 0 && (
                                    <div><strong>ถึงระดับน้ำ:</strong> {p.items_reached.join(", ")}</div>
                                  )}
                                  {p.items_at_risk.length > 0 && (
                                    <div className="subtle"><strong>น้ำใกล้ถึง:</strong> {p.items_at_risk.join(", ")}</div>
                                  )}
                                </>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </section>
          )}

          {/* Spatial Context Map & Data Source Attribution */}
          <section className="map-section" aria-labelledby="monthly-map-heading">
            <h2 id="monthly-map-heading">สถานีวัดน้ำและจุดตรวจวัดบนถนนอยู่ตรงไหนของแขวงอนุสาวรีย์ เขตบางเขน?</h2>
            <p className="subtle">
              ข้อมูลระดับน้ำคลองมาจากสถานีวัดน้ำคลองบางบัว ({bundle.station.station_name_th} · {bundle.station.location_note})
              ส่วนจุดตรวจวัดน้ำบนถนน 6 จุดอยู่ในแขวงอนุสาวรีย์ เขตบางเขนโดยตรง
            </p>
            <MiniContextMap
              khwaengMap={bundle.khwaengMap}
              activeWetCodes={showPopnix && hourRow ? hourRow.wet_sensor_codes : []}
            />
          </section>
        </>
      )}
    </article>
  );
}
