import React from "react";
import { Sliders, CloudRain, Home, CheckCircle2, AlertTriangle, XCircle } from "lucide-react";

const STATUS_BADGE = {
  safe: { label: "ไม่ถึงระดับ", icon: CheckCircle2, cls: "asset-safe" },
  at_risk: { label: "ใกล้ถึง", icon: AlertTriangle, cls: "asset-risk" },
  submerged: { label: "จมน้ำ (สมมติ)", icon: XCircle, cls: "asset-submerged" },
  unknown: { label: "งดประเมิน", icon: AlertTriangle, cls: "asset-unknown" },
};

export default function SimulationControls({
  appMode,
  onEnterWhatIf,
  onReturnReplay,
  freeboardCm,
  onChangeFreeboard,
  floorAboveBankCm,
  onChangeFloorAboveBank,
  rainVisualMmHr,
  onChangeRainVisual,
  houseEval,
  peakOverflowCm,
}) {
  return (
    <aside className="panel-card controls-panel">
      <div className="panel-header">
        <div>
          <span className="section-tag tag-hypothetical">แผงควบคุม What-If &amp; ค่าสมมติบ้านตัวอย่าง</span>
          <h2>ปรับพารามิเตอร์แบบจำลอง</h2>
        </div>
        {appMode === "whatif" ? (
          <button type="button" className="btn-secondary" onClick={onReturnReplay}>
            กลับโหมด Replay
          </button>
        ) : (
          <button type="button" className="btn-secondary" onClick={onEnterWhatIf}>
            <Sliders size={14} /> ทดลอง What-If
          </button>
        )}
      </div>

      {/* Group 1: Canal water level (Real Replay vs What-If) */}
      <div className="control-group">
        <div className="control-label-row">
          <label htmlFor="freeboard-slider">
            ระยะห่างน้ำกับขอบตลิ่ง (ซม.)
            <span className="pill-inline">
              {appMode === "whatif" ? "ค่าทดลอง What-If" : "ค่าจากเหตุการณ์"}
            </span>
          </label>
          <strong>
            {freeboardCm !== null && freeboardCm !== undefined
              ? `${freeboardCm > 0 ? "+" : ""}${freeboardCm.toFixed(1)} ซม.`
              : "ไม่มีข้อมูล"}
          </strong>
        </div>
        <input
          id="freeboard-slider"
          type="range"
          min={-100}
          max={150}
          step={1}
          value={freeboardCm ?? 0}
          onChange={(e) => onChangeFreeboard(Number(e.target.value))}
          className="range-slider"
        />
        <div className="slider-scale">
          <span>-100 (ล้นหนัก)</span>
          <span>0 (สันตลิ่ง)</span>
          <span>+50</span>
          <span>+100</span>
          <span>+150 (ปกติ)</span>
        </div>

        <div className="preset-row">
          <button type="button" className="chip-btn" onClick={() => onChangeFreeboard(110)}>
            ปกติ (+110)
          </button>
          <button type="button" className="chip-btn" onClick={() => onChangeFreeboard(75)}>
            เฝ้าระวัง (+75)
          </button>
          <button type="button" className="chip-btn" onClick={() => onChangeFreeboard(20)}>
            ใกล้ล้น (+20)
          </button>
          <button type="button" className="chip-btn" onClick={() => onChangeFreeboard(Math.round(peakOverflowCm))}>
            จุดล้นสูงสุด ({peakOverflowCm.toFixed(1)})
          </button>
          <button type="button" className="chip-btn" onClick={() => onChangeFreeboard(-90)}>
            สมมติล้นหนัก (-90)
          </button>
        </div>
      </div>

      {/* Group 2: User-set hypothetical house floor elevation */}
      <div className="control-group control-hypothetical">
        <div className="control-label-row">
          <label htmlFor="floor-slider">
            <Home size={14} className="inline-icon" /> พื้นบ้านชั้น 1 สูงกว่าสันตลิ่ง (ซม.)
            <span className="pill-inline pill-hyp">ค่าสมมติที่ผู้ใช้ตั้งเอง</span>
          </label>
          <strong>{floorAboveBankCm > 0 ? "+" : ""}{floorAboveBankCm} ซม.</strong>
        </div>
        <input
          id="floor-slider"
          type="range"
          min={-20}
          max={100}
          step={5}
          value={floorAboveBankCm}
          onChange={(e) => onChangeFloorAboveBank(Number(e.target.value))}
          className="range-slider"
        />
        <div className="slider-scale">
          <span>-20 ซม. (ต่ำกว่าตลิ่ง)</span>
          <span>0 (เท่าตลิ่ง)</span>
          <span>+50 ซม.</span>
          <span>+100 ซม.</span>
        </div>
      </div>

      {/* Group 3: Visual-only rain particles */}
      <div className="control-group control-hypothetical">
        <div className="control-label-row">
          <label htmlFor="rain-slider">
            <CloudRain size={14} className="inline-icon" /> เอฟเฟกต์ฝนในฉาก 3D (มม./ชม.)
            <span className="pill-inline pill-hyp">เฉพาะภาพ ไม่บวกความสูงน้ำ</span>
          </label>
          <strong>{rainVisualMmHr} มม./ชม.</strong>
        </div>
        <input
          id="rain-slider"
          type="range"
          min={0}
          max={150}
          step={5}
          value={rainVisualMmHr}
          onChange={(e) => onChangeRainVisual(Number(e.target.value))}
          className="range-slider"
        />
      </div>

      {/* Hypothetical ground-floor assets list */}
      <div className="subsection">
        <h3>
          รายการทรัพย์สินในบ้านตัวอย่างสมมติ{" "}
          <span className="muted-inline">
            (ความลึกในบ้าน: {houseEval.active ? `${houseEval.waterDepthInHouseCm.toFixed(1)} ซม.` : "งดประเมิน"})
          </span>
        </h3>
        <ul className="asset-list">
          {houseEval.assets.map((asset) => {
            const info = STATUS_BADGE[asset.status] || STATUS_BADGE.unknown;
            const Icon = info.icon;
            return (
              <li key={asset.id} className={`asset-item ${info.cls}`}>
                <div>
                  <strong>{asset.nameTh}</strong>
                  <span className="asset-meta">{asset.heightLabelTh}</span>
                </div>
                <span className="asset-status">
                  <Icon size={14} /> {info.label}
                </span>
              </li>
            );
          })}
        </ul>
      </div>

      {/* Soft non-official readiness notes */}
      {houseEval.active && houseEval.readinessNotes.length > 0 && (
        <div className="readiness-box">
          <h4>ข้อควรพิจารณาเบื้องต้น (แบบจำลองสมมติ — ไม่ใช่คำสั่งทางการ)</h4>
          <ul>
            {houseEval.readinessNotes.map((note, idx) => (
              <li key={idx}>{note}</li>
            ))}
          </ul>
        </div>
      )}
    </aside>
  );
}
