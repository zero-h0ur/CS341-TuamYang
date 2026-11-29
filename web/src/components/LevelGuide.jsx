import React from "react";
import { roadBands, toneForTier } from "../domain/latestStatus.js";

const CANAL_ORDER = ["CRITICAL_OVERFLOW", "HIGH_ALERT", "WATCH", "NORMAL", "NO_TELEMETRY"];

/** Plain range text built from the tier bounds in meta.risk_tiers (cm below the bank). */
function canalRangeText(tier) {
  if (!tier.is_telemetry_tier) return "สถานีไม่ส่งค่าในชั่วโมงนั้น (ไม่ใช่ 0)";
  const lo = tier.min_freeboard_m === null || tier.min_freeboard_m === undefined ? null : Math.round(tier.min_freeboard_m * 100);
  const hi = tier.max_freeboard_m === null || tier.max_freeboard_m === undefined ? null : Math.round(tier.max_freeboard_m * 100);
  if (hi === 0 && lo === null) return "น้ำเสมอหรือสูงกว่าสันตลิ่ง";
  if (lo === 0 && hi !== null) return `ต่ำกว่าตลิ่งไม่เกิน ${hi} ซม.`;
  if (lo !== null && hi !== null) return `ต่ำกว่าตลิ่ง ${lo}–${hi} ซม.`;
  if (lo !== null) return `ต่ำกว่าตลิ่งเกิน ${lo} ซม.`;
  return tier.range_th || "";
}

export function LevelChip({ tone, children }) {
  return <span className={`level-chip level-${tone}`}>{children}</span>;
}

/**
 * Collapsible explanation of every level used on the site.
 * Canal levels come from meta.risk_tiers, road levels from meta.road_flood_definition.
 */
export default function LevelGuide({ meta, currentTierId = null, currentRoadBand = null, currentCanalText = null, defaultOpen = false }) {
  const tiersById = Object.fromEntries((meta?.risk_tiers || []).map((t) => [t.id, t]));
  const canalTiers = CANAL_ORDER.map((id) => tiersById[id]).filter(Boolean);
  const bands = roadBands(meta?.road_flood_definition);

  return (
    <details className="level-guide" open={defaultOpen}>
      <summary>ระดับที่ใช้ในเว็บนี้หมายถึงอะไร</summary>
      <div className="level-guide-grid">
        <section aria-labelledby="level-canal-heading">
          <h3 id="level-canal-heading">น้ำในคลอง (วัดจากสันตลิ่ง)</h3>
          <ul>
            {canalTiers.map((t) => {
              const isNow = t.id === currentTierId;
              return (
                <li key={t.id} className={isNow ? "is-now" : undefined}>
                  <LevelChip tone={toneForTier(t.id)}>{t.label_th}</LevelChip>
                  <span>
                    {canalRangeText(t)}
                    {isNow && <strong className="now-mark">ตอนนี้{currentCanalText ? ` ${currentCanalText}` : ""}</strong>}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
        <section aria-labelledby="level-road-heading">
          <h3 id="level-road-heading">น้ำบนผิวถนน (จุดตรวจวัด 6 จุด)</h3>
          <ul>
            {bands.map((b) => {
              const isNow = b.id === currentRoadBand;
              return (
                <li key={b.id} className={isNow ? "is-now" : undefined}>
                  <LevelChip tone={b.tone}>{b.label}</LevelChip>
                  <span>
                    {b.text}
                    {isNow && <strong className="now-mark">ตอนนี้</strong>}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      </div>
      <p className="level-guide-note">
        ค่าจากจุดตรวจวัดใช้ได้เฉพาะตำแหน่งนั้น ถนนใกล้เคียงอาจลึกหรือตื้นกว่า · ระดับเหล่านี้ใช้เพื่อการศึกษา ไม่ใช่ระดับเตือนภัยทางการ
      </p>
    </details>
  );
}
