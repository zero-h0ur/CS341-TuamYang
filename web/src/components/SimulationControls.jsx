import React from "react";
import { describeCanalLevel } from "../StoryPages.jsx";

const assetLabels = {
  safe: "น้ำยังไม่ถึง",
  at_risk: "น้ำใกล้ถึง",
  submerged: "น้ำถึงระดับนี้",
  unknown: "ประเมินไม่ได้",
};

export default function SimulationControls({
  freeboardCm, onChangeFreeboard, floorAboveBankCm, onChangeFloorAboveBank,
  rainVisualMmHr, onChangeRainVisual, onReset, houseEval, waterSource,
}) {
  const waterLabel = describeCanalLevel(freeboardCm);
  const floorLabel = floorAboveBankCm === 0 ? "เท่าขอบตลิ่ง"
    : (floorAboveBankCm > 0 ? "สูงกว่าขอบตลิ่ง " : "ต่ำกว่าขอบตลิ่ง ") + Math.abs(floorAboveBankCm) + " ซม.";

  return (
    <aside className="model-controls" aria-labelledby="model-controls-title">
      <div className="model-result">
        <h2 id="model-controls-title">ระดับน้ำในบ้านตัวอย่าง</h2>
        <p className="model-depth" role="status" aria-atomic="true">
          <span className="sr-only">ระดับน้ำในบ้านตัวอย่าง </span>
          {houseEval.active ? <><strong>{houseEval.waterDepthInHouseCm.toFixed(1)}</strong> ซม.</> : "ประเมินไม่ได้"}
        </p>
        {houseEval.active && <p className="subtle">{houseEval.waterDepthInHouseCm === 0 ? "น้ำยังไม่ถึงพื้นชั้น 1 ตามแบบจำลอง" : "วัดจากพื้นชั้น 1 ขึ้นมาในแบบจำลอง"}</p>}
      </div>
      <div className="model-context">{waterSource}</div>
      <div className="model-slider">
        <label htmlFor="canal-level">ระดับน้ำคลอง</label>
        <span className="slider-value">{waterLabel}</span>
        <input id="canal-level" type="range" min="-150" max="100" step="0.1" value={-freeboardCm}
          aria-valuetext={waterLabel} onChange={(event) => onChangeFreeboard(-Number(event.target.value))} />
        <div className="range-ends" aria-hidden="true"><span>ต่ำกว่าตลิ่ง</span><span>สูงกว่าตลิ่ง</span></div>
      </div>
      <div className="model-slider">
        <label htmlFor="floor-level">ความสูงพื้นบ้าน</label>
        <span className="slider-value">{floorLabel}</span>
        <input id="floor-level" type="range" min="-20" max="100" step="5" value={floorAboveBankCm}
          aria-valuetext={floorLabel} onChange={(event) => onChangeFloorAboveBank(Number(event.target.value))} />
        <div className="range-ends" aria-hidden="true"><span>พื้นต่ำ</span><span>พื้นสูง</span></div>
      </div>
      <button type="button" className="text-button" onClick={onReset}>คืนค่าเริ่มต้น</button>
      <details className="disclosure">
        <summary>ดูผลต่อสิ่งของในบ้าน</summary>
        <ul className="asset-list">
          {houseEval.assets.map((asset) => (
            <li key={asset.id}>
              <div><strong>{asset.nameTh}</strong><span>{asset.heightLabelTh}</span></div>
              <span>{assetLabels[asset.status]}</span>
            </li>
          ))}
        </ul>
      </details>
      <details className="disclosure">
        <summary>ตั้งค่าฝนในภาพและดูวิธีคำนวณ</summary>
        <div className="model-slider">
          <label htmlFor="scene-rain">ฝนในภาพ</label>
          <span className="slider-value">{rainVisualMmHr} มม./ชม.</span>
          <input id="scene-rain" type="range" min="0" max="150" step="5" value={rainVisualMmHr}
            aria-valuetext={rainVisualMmHr + " มม. ต่อชั่วโมง"} onChange={(event) => onChangeRainVisual(Number(event.target.value))} />
        </div>
        <p className="subtle">ฝนในภาพมีไว้ให้เห็นบรรยากาศและไม่มีผลคำนวณระดับน้ำ</p>
        <p className="subtle">เมื่อระดับน้ำคลองถึงขอบตลิ่ง แบบจำลองจะเทียบระดับน้ำกับพื้นบ้าน หากน้ำยังต่ำกว่าขอบตลิ่ง ระบบให้ระดับน้ำในบ้านเป็น 0 ซม.</p>
      </details>
    </aside>
  );
}
