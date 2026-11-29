import React, { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import { loadMonthData, loadMonthlyIndex } from "../services/dataLoader.js";
import { roadBands, summarizeLatest } from "../domain/latestStatus.js";
import LevelGuide, { LevelChip } from "./LevelGuide.jsx";

function canalValue(fb) {
  if (fb === null) return { main: "—", unit: "ไม่มีข้อมูล" };
  const r = Math.round(fb);
  if (r > 0) return { main: String(r), unit: "ซม. ต่ำกว่าตลิ่ง" };
  if (r < 0) return { main: `+${Math.abs(r)}`, unit: "ซม. สูงกว่าตลิ่ง" };
  return { main: "0", unit: "ซม. เสมอตลิ่ง" };
}

function trendText(canal) {
  if (canal.prevFreeboardCm === null || !canal.trend) return "ไม่มีข้อมูล 24 ชม. ก่อนให้เทียบ";
  const prev = Math.round(canal.prevFreeboardCm);
  const prevText = prev >= 0 ? `${prev} ซม. ต่ำกว่าตลิ่ง` : `${Math.abs(prev)} ซม. สูงกว่าตลิ่ง`;
  const dir = { rising: `น้ำขึ้น ${canal.trend.changeCm} ซม.`, falling: `น้ำลง ${canal.trend.changeCm} ซม.`, steady: "คงที่" }[canal.trend.direction];
  return `24 ชม. ก่อน: ${prevText} · ${dir}`;
}

/**
 * Home-page panel with the newest hour in the monthly archive.
 * Reads monthly/index.json and the latest month file that the monthly tab already uses.
 */
export default function LatestStatusPanel({ meta }) {
  const [state, setState] = useState({ status: "loading", summary: null });

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const indexDoc = await loadMonthlyIndex();
        const monthId = (indexDoc.latest_hour_bkk || "").slice(0, 7);
        const monthDoc = await loadMonthData(monthId);
        const summary = summarizeLatest({ indexDoc, monthDoc, meta });
        if (active) setState({ status: summary ? "ready" : "empty", summary });
      } catch {
        if (active) setState({ status: "error", summary: null });
      }
    })();
    return () => { active = false; };
  }, [meta]);

  if (state.status === "loading") {
    return <p className="latest-panel latest-panel-state" role="status">กำลังโหลดสถานะล่าสุด…</p>;
  }
  if (state.status !== "ready") {
    return <p className="latest-panel latest-panel-state">ยังไม่มีข้อมูลล่าสุดให้แสดง</p>;
  }

  const s = state.summary;
  const cv = canalValue(s.canal.freeboardCm);
  const band = roadBands(meta?.road_flood_definition).find((b) => b.id === s.road.band);
  const dayMax = s.road.dayCensored ? "≥ 20 ซม." : s.road.dayMaxCm === null ? "ไม่มีข้อมูล" : `${Math.round(s.road.dayMaxCm)} ซม.`;
  const drillHref = `#/monthly?date=${s.latestDt}&hour=${s.latestHour}`;

  return (
    <>
      <section className="latest-panel" aria-labelledby="latest-heading">
        <div className="latest-head">
          <h2 id="latest-heading">สถานะล่าสุดในข้อมูล</h2>
          <p>
            ข้อมูลถึง <strong>{s.latestLabel} น.</strong>
            {s.ageLabel && <> · {s.ageLabel}</>} · อัปเดตวันละครั้ง ไม่ใช่เรียลไทม์
          </p>
        </div>
        <dl className="latest-grid">
          <div>
            <dt>น้ำในคลองบางบัว</dt>
            <dd className="latest-value">{cv.main} <span>{cv.unit}</span></dd>
            <dd><LevelChip tone={s.canal.tone}>{s.canal.tierLabel}</LevelChip></dd>
            <dd className="latest-sub">{trendText(s.canal)}</dd>
          </div>
          <div>
            <dt>น้ำบนถนน (จุดตรวจวัด {s.road.usable || 0} จุด)</dt>
            {s.road.usable > 0 ? (
              <dd className="latest-value">{s.road.wetCount} <span>จาก {s.road.usable} จุดพบน้ำ</span></dd>
            ) : (
              <dd className="latest-value">— <span>ไม่มีข้อมูล</span></dd>
            )}
            {band && <dd><LevelChip tone={band.tone}>{band.id === "dry" ? "ไม่พบน้ำ" : band.label}</LevelChip></dd>}
            <dd className="latest-sub">สูงสุดทั้งวัน: {dayMax}</dd>
          </div>
          <div>
            <dt>ฝนสะสม 24 ชั่วโมง</dt>
            <dd className="latest-value">{s.rain24 === null ? "—" : s.rain24} <span>{s.rain24 === null ? "ไม่มีข้อมูล" : "มม."}</span></dd>
            <dd className="latest-sub">สถานี{meta?.scope?.paired_rain_station?.station_name_th || "วัดฝนคู่กับคลอง"}</dd>
          </div>
          <div>
            <dt>เรื่องแจ้งในแอป Traffy ({s.traffy?.label || "—"})</dt>
            {s.traffy?.available ? (
              <>
                <dd className="latest-value">{s.traffy.flood} <span>เรื่องน้ำท่วม</span></dd>
                <dd className="latest-sub">จากทั้งหมด {s.traffy.total} เรื่องในแขวง</dd>
              </>
            ) : (
              <dd className="latest-value">— <span>ยังไม่มีข้อมูล Traffy</span></dd>
            )}
          </div>
        </dl>
        <div className="latest-foot">
          <span>ข้อมูล: สำนักการระบายน้ำ กทม. ผ่าน POPNIX Flood, สสน. และ Traffy Fondue · ไม่ใช่ประกาศเตือนภัย</span>
          <a href={drillHref}>
            ดูวันนี้รายชั่วโมง <ArrowRight size={16} aria-hidden="true" />
          </a>
        </div>
      </section>
      <LevelGuide
        meta={meta}
        currentTierId={s.canal.tierId}
        currentRoadBand={s.road.band}
        currentCanalText={cv.main === "—" ? null : `${cv.main} ${cv.unit}`}
      />
    </>
  );
}
