import React, { useEffect, useRef, useState } from "react";
import { FloodSceneManager } from "../scene/FloodSceneManager.js";
import { DATA_STATUS_META } from "../domain/dataStatus.js";

const cameraAngles = [
  ["overview", "มุมรวม"],
  ["interior", "ชั้น 1"],
  ["canal", "ริมคลอง"],
  ["road", "ถนน (POPNIX)"],
];

export default function House3DViewport({
  freeboardCm,
  floorAboveBankCm,
  rainVisualMmHr,
  houseEval,
  dataStatus,
  activeFixture,
  showRoadWater = false,
  roadDepthCm = 0,
  roadDepthCensored = false,
}) {
  const containerRef = useRef(null);
  const managerRef = useRef(null);
  const [cutaway, setCutaway] = useState(true);
  const [touchRotation, setTouchRotation] = useState(false);
  const [webglError, setWebglError] = useState(false);

  useEffect(() => {
    try {
      managerRef.current = new FloodSceneManager(containerRef.current);
      setWebglError(false);
    } catch {
      setWebglError(true);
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
      showRoadWater,
      roadDepthCm,
      roadDepthCensored,
    });
  }, [
    freeboardCm,
    floorAboveBankCm,
    rainVisualMmHr,
    cutaway,
    houseEval,
    showRoadWater,
    roadDepthCm,
    roadDepthCensored,
  ]);

  const status = DATA_STATUS_META[dataStatus];
  return (
    <figure className="model-figure">
      <div className="canvas-stage">
        <div className="three-canvas-host" data-touch-rotation={touchRotation} ref={containerRef} aria-hidden="true" />
        {(webglError || !houseEval.active) && (
          <div className="scene-message" role="status">
            <strong>{webglError ? "อุปกรณ์นี้เปิดภาพ 3D ไม่ได้" : status.labelTh}</strong>
            <p>{webglError ? "ยังปรับค่าและอ่านผลจำลองจากตัวเลขได้" : activeFixture?.reason_th || status.descriptionTh}</p>
          </div>
        )}
      </div>
      {!webglError && (
        <figcaption>
          <details className="disclosure" onToggle={(event) => {
            if (!event.currentTarget.open) setTouchRotation(false);
          }}>
            <summary>ปรับมุมมองบ้าน</summary>
            <div className="toolbar">
              <button className="button button-outline" type="button" aria-pressed={cutaway}
                onClick={() => setCutaway((value) => !value)}>เปิดผนังดูภายใน</button>
              {cameraAngles.map(([id, label]) => (
                <button key={id} className="button button-plain" type="button"
                  onClick={() => managerRef.current?.setCameraPreset(id)}>{label}</button>
              ))}
              <button type="button" className="button button-outline touch-rotation" aria-pressed={touchRotation}
                onClick={() => setTouchRotation((value) => !value)}>ลากเพื่อหมุนภาพ</button>
            </div>
            <p className="subtle model-mouse-instruction">ลากภาพเพื่อหมุน หรือเลือกมุมกล้องจากปุ่มด้านบน</p>
          </details>
        </figcaption>
      )}
    </figure>
  );
}
