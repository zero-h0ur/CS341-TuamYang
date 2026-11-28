import React, { useEffect, useRef, useState } from "react";
import { Eye, EyeOff, Lock, Camera } from "lucide-react";
import { FloodSceneManager } from "../scene/FloodSceneManager.js";
import { DATA_STATUS_META } from "../domain/dataStatus.js";

export default function House3DViewport({
  freeboardCm,
  floorAboveBankCm,
  rainVisualMmHr,
  houseEval,
  dataStatus,
  activeFixture,
}) {
  const containerRef = useRef(null);
  const managerRef = useRef(null);
  const [cutaway, setCutaway] = useState(true);
  const [webglError, setWebglError] = useState(null);

  useEffect(() => {
    if (!containerRef.current) return;
    try {
      managerRef.current = new FloodSceneManager(containerRef.current);
      setWebglError(null);
    } catch (err) {
      setWebglError(err?.message || "ไม่สามารถเริ่มต้น WebGL 3D ได้");
    }
    return () => {
      managerRef.current?.dispose();
      managerRef.current = null;
    };
  }, []);

  useEffect(() => {
    managerRef.current?.setState({
      freeboardCm,
      floorAboveBankCm,
      rainVisualMmHr,
      cutaway,
      assets: houseEval.assets,
      active: houseEval.active,
    });
  }, [freeboardCm, floorAboveBankCm, rainVisualMmHr, cutaway, houseEval]);

  const statusInfo = DATA_STATUS_META[dataStatus] || DATA_STATUS_META.NO_DATA;

  return (
    <section className="panel-card viewport-card">
      <div className="panel-header">
        <div>
          <span className="section-tag tag-hypothetical">แบบจำลองบ้านตัวอย่างสมมติ (ไม่ใช่ระดับพื้นบ้านจริงรายหลัง)</span>
          <h2>ภาพจำลอง 3 มิติริมคลอง — แสดงความสูงน้ำเทียบพื้นบ้านตัวอย่าง</h2>
        </div>
        <div className="viewport-toolbar">
          <button
            type="button"
            className={`btn-secondary ${cutaway ? "btn-active" : ""}`}
            onClick={() => setCutaway((v) => !v)}
          >
            {cutaway ? <Eye size={14} /> : <EyeOff size={14} />}
            {cutaway ? "ผนังโปร่งใส (Cutaway)" : "ผนังทึบ"}
          </button>
          <button type="button" className="btn-ghost" onClick={() => managerRef.current?.setCameraPreset("overview")}>
            <Camera size={13} /> มุมรวม
          </button>
          <button type="button" className="btn-ghost" onClick={() => managerRef.current?.setCameraPreset("interior")}>
            ชั้น 1
          </button>
          <button type="button" className="btn-ghost" onClick={() => managerRef.current?.setCameraPreset("canal")}>
            ริมตลิ่ง
          </button>
        </div>
      </div>

      <div className="canvas-stage">
        <div ref={containerRef} className="three-canvas-host" />

        {/* Live HUD inside 3D viewport */}
        {houseEval.active && !webglError && (
          <div className="hud-overlay">
            <div className="hud-chip">
              <span>ระยะพ้นตลิ่ง</span>
              <strong>{freeboardCm > 0 ? "+" : ""}{freeboardCm.toFixed(1)} ซม.</strong>
            </div>
            <div className="hud-chip">
              <span>พื้นบ้านสมมติสูงกว่าตลิ่ง</span>
              <strong>{floorAboveBankCm > 0 ? "+" : ""}{floorAboveBankCm} ซม.</strong>
            </div>
            <div className={`hud-chip ${houseEval.waterDepthInHouseCm > 0 ? "hud-danger" : ""}`}>
              <span>ความลึกน้ำในบ้านตัวอย่าง</span>
              <strong>{houseEval.waterDepthInHouseCm.toFixed(1)} ซม.</strong>
            </div>
          </div>
        )}

        {/* Lock overlay when ANOMALY or NO_DATA */}
        {!houseEval.active && (
          <div className="scene-lock-overlay">
            <Lock size={28} />
            <h3>งดขับฉาก 3 มิติอัตโนมัติ ({statusInfo.labelTh})</h3>
            <p>{activeFixture?.reason_th || statusInfo.descriptionTh}</p>
            <p className="lock-hint">
              ระบบจะไม่เดาค่าระดับน้ำเป็น 0 — เลือกชั่วโมงอื่นบนแถบ Replay หรือสลับไปโหมดทดลองสมมติ (What-If) เพื่อทดลองด้วยตนเอง
            </p>
          </div>
        )}

        {webglError && (
          <div className="scene-lock-overlay">
            <h3>ไม่สามารถแสดงผล WebGL 3D ได้</h3>
            <p>{webglError}</p>
          </div>
        )}
      </div>

      <p className="footnote">
        ลากเมาส์เพื่อหมุนมุมกล้อง · เลื่อนลูกกลิ้งเพื่อซูม · สูตรบ้านตัวอย่าง: หากน้ำต่ำกว่าตลิ่ง (freeboard &gt; 0) น้ำในบ้านเป็น 0 เสมอ; หากล้นตลิ่ง ความลึกในบ้าน = max(0, −freeboard − ความสูงพื้นบ้าน)
      </p>
    </section>
  );
}
