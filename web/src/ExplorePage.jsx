import React, { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Box, Layers, RotateCcw } from "lucide-react";
import StackedTimelineChart from "./components/StackedTimelineChart.jsx";
import House2DCrossSection from "./components/House2DCrossSection.jsx";
import ComparisonSection from "./components/ComparisonSection.jsx";
import MiniContextMap from "./components/MiniContextMap.jsx";
import {
  formatRelativeBankLevel,
  formatRelativeBankShort,
  formatRoadSensorSummary,
  freeboardToRelativeBankCm,
  relativeBankToFreeboardCm,
} from "./domain/waterLevel.js";
import { evaluateHypotheticalHouse } from "./domain/damageModel.js";
import { classifyTierFromMeta } from "./domain/riskEvaluator.js";
import { PLAIN_GLOSSARY } from "./domain/glossary.js";
import { DATA_STATUSES } from "./domain/dataStatus.js";

const House3DViewport = lazy(() => import("./components/House3DViewport.jsx"));

function shouldPrefer2DByDefault() {
  if (typeof window === "undefined") return false;
  const isNarrow = window.matchMedia?.("(max-width: 767px)")?.matches;
  const prefersReduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  return Boolean(isNarrow || prefersReduced);
}

/**
 * Unified Explore Page combining:
 * 1. Event Window Switcher (ช่วงที่ 1 / ช่วงที่ 2)
 * 2. Synchronized Stacked Timeline (Rain, Canal Level, Road Sensors in W2, Traffy Reports)
 * 3. Synchronized 3D / 2D Hypothetical House with Real-Data vs What-If mode toggle
 * 4. Side-by-side 2-window Comparison (no combined row) + Context Map + Plain-Thai Glossary
 */
export default function ExplorePage({
  bundle,
  initialWindow = "sep24_26",
  initialHour = null,
  initialMode = "real",
  focusSection = null,
}) {
  const [windowId, setWindowId] = useState(
    bundle.replays?.[initialWindow] ? initialWindow : "sep24_26"
  );
  const replay = bundle.replays[windowId] || bundle.replay;

  const defaultHourIndex = useMemo(() => {
    if (initialHour !== null && initialHour >= 0 && initialHour < replay.timeline.length) {
      return initialHour;
    }
    return replay.peak_overflow_hour?.index ?? 0;
  }, [initialHour, replay]);

  const [selectedIndex, setSelectedIndex] = useState(defaultHourIndex);
  const [mode, setMode] = useState(initialMode === "whatif" ? "whatif" : "real");
  const [showPopnix, setShowPopnix] = useState(true);
  const [floorAboveBankCm, setFloorAboveBankCm] = useState(20);
  const [customRelBankCm, setCustomRelBankCm] = useState(40);
  const [customRainMmHr, setCustomRainMmHr] = useState(0);
  const [use3D, setUse3D] = useState(() => !shouldPrefer2DByDefault());
  const [activeFixtureId, setActiveFixtureId] = useState("");

  // Sync hour when window changes
  useEffect(() => {
    if (initialHour !== null && windowId === initialWindow && initialHour < replay.timeline.length) {
      setSelectedIndex(initialHour);
    } else {
      setSelectedIndex(replay.peak_overflow_hour?.index ?? 0);
    }
  }, [windowId, replay, initialHour, initialWindow]);

  // Optional scroll to comparison section (legacy #/analysis redirect)
  useEffect(() => {
    if (focusSection === "comparison") {
      const el = document.getElementById("comparison-section");
      el?.scrollIntoView({ behavior: "smooth" });
    }
  }, [focusSection]);

  const hourRow = replay.timeline[selectedIndex] || replay.timeline[0];

  // Dev-only synthetic fixture (only available in DEV && ?debug=1)
  const activeFixture = useMemo(() => {
    if (!activeFixtureId || !bundle.devFixtures?.fixtures) return null;
    return bundle.devFixtures.fixtures.find((f) => f.id === activeFixtureId) || null;
  }, [activeFixtureId, bundle.devFixtures]);

  // Determine effective data status & freeboardCm for the house scene
  const effectiveStatus = activeFixture
    ? activeFixture.data_status
    : mode === "whatif"
      ? DATA_STATUSES.NORMAL
      : hourRow.data_status;

  const effectiveFreeboardCm = activeFixture
    ? activeFixture.min_freeboard_cm
    : mode === "whatif"
      ? relativeBankToFreeboardCm(customRelBankCm)
      : hourRow.min_freeboard_cm;

  const rainVisualMmHr = mode === "whatif"
    ? customRainMmHr
    : replay.has_hourly_rain
      ? Math.min(120, Number(hourRow.r1h_mm || 0) * 3)
      : 0;

  const tier = useMemo(
    () => classifyTierFromMeta(effectiveFreeboardCm, bundle.meta.risk_tiers, effectiveStatus),
    [effectiveFreeboardCm, bundle.meta.risk_tiers, effectiveStatus]
  );

  const houseEval = useMemo(
    () =>
      evaluateHypotheticalHouse({
        freeboardCm: effectiveFreeboardCm,
        floorAboveBankCm,
        dataStatus: effectiveStatus,
      }),
    [effectiveFreeboardCm, floorAboveBankCm, effectiveStatus]
  );

  const matchedMilestone = replay.milestones?.find((m) => m.index === selectedIndex);

  function switchToWhatIf() {
    const currentRel = freeboardToRelativeBankCm(hourRow.min_freeboard_cm);
    setCustomRelBankCm(currentRel !== null ? Math.round(currentRel) : 20);
    setMode("whatif");
  }

  return (
    <article className="inner-page explore-page">
      <header className="page-heading">
        <h1>เกิดอะไรขึ้นในแต่ละชั่วโมงที่แขวงอนุสาวรีย์ เขตบางเขน?</h1>
        <p>
          เลือกช่วงเวลาและเลื่อนดูเหตุการณ์รายชั่วโมง กราฟ ข้อความอธิบาย และภาพบ้านตัวอย่างจะเปลี่ยนตามชั่วโมงเดียวกัน
        </p>

        {/* Window Switcher */}
        <div className="window-tabs" role="tablist" aria-label="เลือกช่วงเหตุการณ์">
          {bundle.meta.event_windows.map((w) => (
            <button
              key={w.id}
              type="button"
              role="tab"
              aria-selected={windowId === w.id}
              className={`window-tab${windowId === w.id ? " active" : ""}`}
              onClick={() => {
                setWindowId(w.id);
                setActiveFixtureId("");
              }}
            >
              <strong>{w.short_label_th}</strong>
              <span>{w.has_road_sensors ? "ครบ 3 แหล่ง (มีจุดตรวจวัดบนถนน)" : "ระดับน้ำคลอง + ฝนรายวัน + แอป"}</span>
            </button>
          ))}
        </div>
      </header>

      {/* 1. Synchronized Stacked Timeline */}
      <StackedTimelineChart
        replay={replay}
        selectedIndex={selectedIndex}
        onSelectIndex={(next) => {
          setSelectedIndex(next);
          setActiveFixtureId("");
        }}
        showPopnix={showPopnix}
        onTogglePopnix={replay.has_road_sensors ? setShowPopnix : null}
      />

      {/* Active Milestone Factual Callout */}
      {matchedMilestone && (
        <div className="milestone-callout" role="status">
          <strong>จุดสำคัญเวลา {matchedMilestone.label_th} — {matchedMilestone.title_th}:</strong>{" "}
          <span>{matchedMilestone.detail_th}</span>
        </div>
      )}

      {/* 2. Current Hour Summary Strip */}
      <section className="hour-facts-grid" aria-label="สรุปข้อมูลของชั่วโมงที่เลือก">
        <div className="fact-box">
          <span className="fact-label">ระดับน้ำคลองบางบัว ({hourRow.label_th})</span>
          <strong>{formatRelativeBankLevel(hourRow.min_freeboard_cm)}</strong>
          <span className="subtle">สถานะ: {tier.label_th} · {bundle.station.location_note}</span>
        </div>

        <div className="fact-box">
          <span className="fact-label">
            {replay.has_hourly_rain ? "ฝนรายชั่วโมง (POPNIX)" : "ฝนรายวันรอบ 07:00–07:00"}
          </span>
          <strong>
            {replay.has_hourly_rain
              ? hourRow.r1h_mm !== null ? `${hourRow.r1h_mm} มม.` : "—"
              : hourRow.rainfall_daily_mm !== null ? `${Math.round(hourRow.rainfall_daily_mm)} มม.` : "—"}
          </strong>
          <span className="subtle">
            {replay.has_hourly_rain
              ? `สะสม 3 ชม.: ${hourRow.r3h_mm !== null ? `${hourRow.r3h_mm} มม.` : "—"}`
              : `รอบ ${hourRow.rain_bucket_label_th} (ไม่ใช้บอกเวลาฝนตกก่อนหรือหลังน้ำขึ้น)`}
          </span>
        </div>

        <div className="fact-box">
          <span className="fact-label">เรื่องแจ้งในแอป Traffy Fondue</span>
          <strong>{hourRow.flood_reports} จาก {hourRow.total_reports} เรื่อง</strong>
          <span className="subtle">
            {hourRow.total_reports === 0
              ? "ไม่มีเรื่องแจ้งเข้ามาในชั่วโมงนี้ (ไม่ใช่ข้อมูลหาย)"
              : `เกี่ยวกับน้ำท่วม ${hourRow.flood_reports} เรื่อง (ไม่แน่ชัด ${hourRow.uncertain_reports} เรื่อง)`}
          </span>
        </div>

        {replay.has_road_sensors && showPopnix && (
          <div className="fact-box fact-box-road">
            <span className="fact-label">จุดตรวจวัดบนถนนจริง (POPNIX 6 จุด)</span>
            <strong>{formatRoadSensorSummary(hourRow, 6)}</strong>
            <span className="subtle">
              {hourRow.wet_sensor_codes?.length
                ? `จุดที่พบน้ำ: ${hourRow.wet_sensor_codes.join(", ")}`
                : "ไม่พบจุดที่มีน้ำขังในชั่วโมงนี้ (ไม่รวมอุโมงค์ TN.BKA.01)"}
            </span>
          </div>
        )}
      </section>

      {/* 3. Unified House Scene (3D / 2D) + Real vs What-If Controls */}
      <section className="house-section" aria-labelledby="house-section-heading">
        <div className="house-section-header">
          <div>
            <h2 id="house-section-heading">บ้านตัวอย่างสมมติเทียบกับระดับน้ำคลอง</h2>
            <p className="subtle">
              บ้านตัวอย่างสมมติ ไม่ใช่ระดับพื้นบ้านจริงรายหลัง — ระดับน้ำคลองในภาพอิงจากสถานีวัดน้ำคลองบางบัว
            </p>
          </div>
          <div className="scene-mode-bar">
            <div className="segmented" role="group" aria-label="โหมดข้อมูลบ้านตัวอย่าง">
              <button
                type="button"
                className={mode === "real" ? "active" : ""}
                onClick={() => setMode("real")}
              >
                ข้อมูลจริงของชั่วโมงนี้
              </button>
              <button
                type="button"
                className={mode === "whatif" ? "active" : ""}
                onClick={switchToWhatIf}
              >
                ลองปรับเอง
              </button>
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
        </div>

        <div className="simulation-layout">
          <div className="house-viewport-wrap">
            {use3D ? (
              <Suspense fallback={<p className="page-state" role="status">กำลังโหลดฉาก 3D…</p>}>
                <House3DViewport
                  freeboardCm={effectiveFreeboardCm}
                  floorAboveBankCm={floorAboveBankCm}
                  rainVisualMmHr={rainVisualMmHr}
                  houseEval={houseEval}
                  dataStatus={effectiveStatus}
                  activeFixture={activeFixture}
                  showRoadWater={Boolean(replay.has_road_sensors && showPopnix && mode === "real")}
                  roadDepthCm={replay.has_road_sensors && showPopnix && mode === "real" ? Number(hourRow.max_road_depth_cm || 0) : 0}
                  roadDepthCensored={Boolean(replay.has_road_sensors && showPopnix && mode === "real" && hourRow.road_depth_censored)}
                />
                {replay.has_road_sensors && showPopnix && mode === "real" && (
                  <div className="road-sensor-badge" role="note">
                    <strong>จุดตรวจวัดบนถนนจริง (แยกจากแบบจำลองบ้าน):</strong>{" "}
                    <span>{formatRoadSensorSummary(hourRow, 6)}</span>
                  </div>
                )}
              </Suspense>
            ) : (
              <House2DCrossSection
                freeboardCm={effectiveFreeboardCm}
                floorAboveBankCm={floorAboveBankCm}
                houseEval={houseEval}
                dataStatus={effectiveStatus}
                activeFixture={activeFixture}
                roadHourRow={replay.has_road_sensors && showPopnix && mode === "real" ? hourRow : null}
              />
            )}
          </div>

          <aside className="model-controls" aria-label="ตัวควบคุมบ้านตัวอย่างสมมติ">
            <div className="model-result">
              <span className="fact-label">
                {mode === "real" ? `น้ำบนพื้นบ้านตัวอย่าง (จากระดับน้ำคลอง · ${hourRow.label_th})` : "น้ำบนพื้นบ้านตัวอย่าง (ค่าที่ลองปรับเอง)"}
              </span>
              <div className="model-depth">
                <strong>
                  {!houseEval.active
                    ? "งดคำนวณ"
                    : `${Math.round(houseEval.waterDepthInHouseCm)} ซม.`}
                </strong>
              </div>
              <p className="subtle">
                {!houseEval.active
                  ? activeFixture?.reason_th || "ไม่มีข้อมูลระดับน้ำในชั่วโมงนี้ จึงไม่เดาค่า"
                  : houseEval.readinessNotes[0]}
              </p>

              {/* Option 1 contextual road alert when canal is below bank but POPNIX detects road water >= 10 cm */}
              {replay.has_road_sensors &&
                showPopnix &&
                mode === "real" &&
                hourRow.min_freeboard_cm !== null &&
                hourRow.min_freeboard_cm > 0 &&
                Number(hourRow.road_sensors_wet_10cm_count || 0) >= 1 && (
                  <div className="road-context-alert" role="status">
                    <strong>น้ำในคลองยังไม่ล้น แต่บนถนนมีน้ำขัง (≥ 10 ซม.):</strong>{" "}
                    <span>
                      {formatRoadSensorSummary(hourRow, 6)} — บ้านที่พื้นต่ำกว่าผิวถนนอาจมีน้ำเข้า
                      แต่ข้อมูลนี้ยังระบุความลึกในบ้านรายหลังไม่ได้ (เซ็นเซอร์ตันเพดานที่ 20 ซม.)
                    </span>
                  </div>
                )}
            </div>

            {/* Floor height slider (always available) */}
            <div className="model-slider">
              <label htmlFor="floor-slider">ความสูงพื้นบ้านสมมติเทียบริมตลิ่ง</label>
              <span className="slider-value">
                {floorAboveBankCm > 0 ? `+${floorAboveBankCm} ซม.` : `${floorAboveBankCm} ซม.`}
              </span>
              <input
                id="floor-slider"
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

            {/* What-if sliders (only in what-if mode) */}
            {mode === "whatif" && (
              <>
                <div className="model-slider">
                  <label htmlFor="water-slider">ลองปรับระดับน้ำคลองเทียบริมตลิ่ง</label>
                  <span className="slider-value">
                    {customRelBankCm > 0 ? `+${customRelBankCm} ซม.` : `${customRelBankCm} ซม.`}
                  </span>
                  <input
                    id="water-slider"
                    type="range"
                    min={-140}
                    max={100}
                    step={5}
                    value={customRelBankCm}
                    onChange={(e) => setCustomRelBankCm(Number(e.target.value))}
                  />
                  <div className="range-ends">
                    <span>ต่ำกว่าตลิ่ง 140 ซม.</span>
                    <span>สูงกว่าตลิ่ง 100 ซม.</span>
                  </div>
                </div>

                {use3D && (
                  <div className="model-slider">
                    <label htmlFor="rain-slider">ความหนาแน่นฝนในภาพ 3D (เพื่อดูบรรยากาศเท่านั้น)</label>
                    <span className="slider-value">{customRainMmHr} มม./ชม.</span>
                    <input
                      id="rain-slider"
                      type="range"
                      min={0}
                      max={120}
                      step={10}
                      value={customRainMmHr}
                      onChange={(e) => setCustomRainMmHr(Number(e.target.value))}
                    />
                  </div>
                )}

                <button
                  type="button"
                  className="button button-outline"
                  onClick={() => setMode("real")}
                >
                  <RotateCcw size={15} aria-hidden="true" />
                  กลับไปใช้ระดับน้ำจริงของชั่วโมงนี้
                </button>
              </>
            )}

            {/* Hypothetical items inside ground floor */}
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

            {/* Dev-only debug fixtures (ONLY visible in DEV && ?debug=1) */}
            {bundle.devFixtures?.fixtures?.length > 0 && (
              <details className="disclosure">
                <summary>โหมดทดสอบสถานะข้อมูล (Dev-Only ?debug=1)</summary>
                <p className="subtle">{bundle.devFixtures.warning_th}</p>
                <div className="toolbar">
                  <button
                    type="button"
                    className="button button-outline"
                    aria-pressed={activeFixtureId === ""}
                    onClick={() => setActiveFixtureId("")}
                  >
                    ข้อมูลจริง
                  </button>
                  {bundle.devFixtures.fixtures.map((fx) => (
                    <button
                      key={fx.id}
                      type="button"
                      className="button button-outline"
                      aria-pressed={activeFixtureId === fx.id}
                      onClick={() => setActiveFixtureId(fx.id)}
                    >
                      {fx.data_status}
                    </button>
                  ))}
                </div>
              </details>
            )}
          </aside>
        </div>
      </section>

      {/* 4. POPNIX vs Canal-only Rate-per-Hour Card (Window 2) */}
      {replay.popnix_impact_summary && (
        <section className="popnix-summary-card" aria-labelledby="popnix-impact-heading">
          <div className="card-kicker">ช่วงที่ 2 · เทียบการมี vs ไม่มีจุดตรวจวัดบนถนน POPNIX</div>
          <h2 id="popnix-impact-heading">{replay.popnix_impact_summary.headline_th}</h2>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>สถานการณ์ (30 ก.ย.–3 ต.ค., รวม 96 ชม.)</th>
                  <th>จำนวนชั่วโมง</th>
                  <th>รายงานน้ำท่วม Traffy</th>
                  <th>อัตราต่อชั่วโมง</th>
                </tr>
              </thead>
              <tbody>
                {[
                  replay.popnix_impact_summary.quadrants.road_only_below_bank,
                  replay.popnix_impact_summary.quadrants.both_canal_and_road,
                  replay.popnix_impact_summary.quadrants.neither,
                ].map((q) => (
                  <tr key={q.label_th}>
                    <th>{q.label_th}</th>
                    <td>{q.hours} ชม.</td>
                    <td>{q.flood_reports} จาก {q.total_reports} เรื่อง</td>
                    <td><strong>{q.flood_per_hour !== null ? `${q.flood_per_hour} เรื่อง/ชม.` : "—"}</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="subtle" style={{ marginTop: "8px" }}>
            {replay.popnix_impact_summary.caveat_th}
          </p>
        </section>
      )}

      {/* 5. Side-by-side 2-Window Evidence & Comparison (NO combined row) */}
      <ComparisonSection comparison={bundle.comparison} meta={bundle.meta} />

      {/* 5. Spatial Context Map */}
      <section className="map-section" aria-labelledby="map-heading">
        <h2 id="map-heading">สถานีวัดน้ำและจุดตรวจวัดบนถนนอยู่ตรงไหนของแขวงอนุสาวรีย์ เขตบางเขน?</h2>
        <p className="subtle">
          สถานีวัดน้ำคลองบางบัว{bundle.station.location_note} ส่วนจุดตรวจวัดน้ำบนถนน 6 จุดอยู่ในแขวงอนุสาวรีย์ เขตบางเขนโดยตรง
        </p>
        <MiniContextMap
          khwaengMap={bundle.khwaengMap}
          activeWetCodes={replay.has_road_sensors && showPopnix ? hourRow.wet_sensor_codes : []}
        />
      </section>

      {/* 6. Plain-Thai Shared Glossary */}
      <section className="glossary-section" aria-labelledby="glossary-heading">
        <h2 id="glossary-heading">คำศัพท์ที่ใช้ในหน้านี้หมายถึงอะไร?</h2>
        <dl className="glossary-list">
          {PLAIN_GLOSSARY.map((item) => (
            <div key={item.term} className="glossary-item">
              <dt>{item.term}</dt>
              <dd>{item.meaning}</dd>
            </div>
          ))}
        </dl>
      </section>
    </article>
  );
}
