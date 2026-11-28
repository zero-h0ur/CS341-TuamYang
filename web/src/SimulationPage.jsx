import React, { useState } from "react";
import { ArrowLeft } from "lucide-react";
import { DATA_STATUSES, hasUsableCanalReading } from "./domain/dataStatus.js";
import { evaluateHypotheticalHouse } from "./domain/damageModel.js";
import House3DViewport from "./components/House3DViewport.jsx";
import SimulationControls from "./components/SimulationControls.jsx";

const exampleFreeboardCm = -35;
const defaultFloorCm = 20;

export default function SimulationPage({ bundle, sourceHour }) {
  const requestedHour = bundle.replay.timeline[sourceHour];
  const measuredHour = hasUsableCanalReading(requestedHour, bundle.station) ? requestedHour : null;
  const initialFreeboard = measuredHour?.min_freeboard_cm ?? exampleFreeboardCm;
  const [freeboardCm, setFreeboardCm] = useState(initialFreeboard);
  const [editedWater, setEditedWater] = useState(false);
  const [floorAboveBankCm, setFloorAboveBankCm] = useState(defaultFloorCm);
  const [rainVisualMmHr, setRainVisualMmHr] = useState(0);
  const [fixture, setFixture] = useState(null);
  const dataStatus = fixture?.data_status ?? DATA_STATUSES.NORMAL;
  const houseEval = evaluateHypotheticalHouse({ freeboardCm, floorAboveBankCm, dataStatus });
  const usesMeasuredWater = measuredHour && !editedWater && !fixture;
  const replayHref = requestedHour ? "#/replay?hour=" + requestedHour.index : "#/replay";

  return (
    <div className="inner-page simulation-page">
      <header className="page-heading">
        <h1>ทดลองบ้าน 3D</h1>
        <p>ลองปรับระดับน้ำคลองและความสูงพื้นบ้าน เพื่อดูว่าน้ำจะถึงพื้นชั้น 1 ของบ้านตัวอย่างหรือไม่</p>
      </header>
      <div className="model-context">
        {usesMeasuredWater ? (
          <p><strong>ระดับน้ำจากสถานี</strong> {bundle.station.station_name_th} · {measuredHour.label_th} น.</p>
        ) : (
          <p><strong>ระดับน้ำสมมติ</strong>{" "}
            {editedWater ? "ตามค่าที่ปรับในหน้านี้" : requestedHour && !measuredHour
              ? "ชั่วโมงที่เลือกไม่มีค่าระดับน้ำที่ใช้ได้ จึงเปิดด้วยสถานการณ์ตัวอย่าง"
              : "จากสถานการณ์ตัวอย่าง"}</p>
        )}
        <p className="subtle">ระดับน้ำในบ้านเป็นผลจำลองจากพื้นบ้านตัวอย่าง</p>
      </div>
      <div className="simulation-layout">
        <House3DViewport
          freeboardCm={freeboardCm}
          floorAboveBankCm={floorAboveBankCm}
          rainVisualMmHr={rainVisualMmHr}
          houseEval={houseEval}
          dataStatus={dataStatus}
          activeFixture={fixture}
        />
        <SimulationControls
          freeboardCm={freeboardCm}
          onChangeFreeboard={(value) => { setFreeboardCm(value); setEditedWater(true); setFixture(null); }}
          floorAboveBankCm={floorAboveBankCm}
          onChangeFloorAboveBank={setFloorAboveBankCm}
          rainVisualMmHr={rainVisualMmHr}
          onChangeRainVisual={setRainVisualMmHr}
          onReset={() => {
            setFreeboardCm(initialFreeboard);
            setEditedWater(false);
            setFloorAboveBankCm(defaultFloorCm);
            setRainVisualMmHr(0);
            setFixture(null);
          }}
          houseEval={houseEval}
        />
      </div>
      {import.meta.env.DEV && bundle.devFixtures?.fixtures && (
        <details className="disclosure">
          <summary>ทดสอบสถานะข้อมูล (สำหรับนักพัฒนา)</summary>
          <div className="toolbar">
            <button type="button" className="button button-outline" onClick={() => setFixture(null)}>ใช้ค่าเดิม</button>
            {bundle.devFixtures.fixtures.map((item) => (
              <button key={item.id} type="button" className="button button-outline" aria-pressed={fixture?.id === item.id}
                onClick={() => setFixture(item)}>{item.label_th}</button>
            ))}
          </div>
        </details>
      )}
      <div className="page-next">
        <a className="text-link" href={replayHref}><ArrowLeft size={17} aria-hidden="true" /> กลับไปดูเหตุการณ์ย้อนหลัง</a>
      </div>
    </div>
  );
}
