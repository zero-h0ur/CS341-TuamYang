import React from "react";
import { formatRelativeBankShort, formatRoadDepthDisplay } from "../domain/waterLevel.js";

/**
 * Lightweight interactive 3-zone 2D SVG cross-section:
 * - Left (X = 0..165): คลองบางบัว (ThaiWater)
 * - Middle (X = 179..415): บ้านตัวอย่างสมมติ (canal-driven floor comparison)
 * - Right (X = 425..560): ผิวถนนในแขวง (POPNIX road sensor water — ONLY shown when POPNIX signal is ON)
 */
export default function House2DCrossSection({
  freeboardCm,
  floorAboveBankCm = 20,
  houseEval,
  dataStatus,
  activeFixture,
  roadHourRow = null,
}) {
  const active = Boolean(houseEval?.active);
  const relCm = freeboardCm !== null && freeboardCm !== undefined ? -Number(freeboardCm) : null;
  const clampedRel = relCm !== null ? Math.max(-130, Math.min(90, relCm)) : -60;
  const clampedFloor = Math.max(-20, Math.min(80, Number(floorAboveBankCm) || 0));

  // SVG coordinates: viewBox 560x300, bank crest = Y 190, 1 cm = 0.62 px
  const bankY = 190;
  const bedY = 272;
  const pxPerCm = 0.62;
  const waterY = bankY - clampedRel * pxPerCm;
  const floorY = bankY - clampedFloor * pxPerCm;
  const houseDepthCm = houseEval?.waterDepthInHouseCm ?? 0;
  const overtopped = active && freeboardCm !== null && Number(freeboardCm) <= 0;

  const hasPopnixSignal = Boolean(roadHourRow && Number(roadHourRow.road_sensors_usable || 0) > 0);
  const roadCount10 = hasPopnixSignal ? Number(roadHourRow.road_sensors_wet_10cm_count || 0) : 0;
  const roadDepthCm = hasPopnixSignal ? Number(roadHourRow.max_road_depth_cm || 0) : 0;
  const roadCensored = Boolean(hasPopnixSignal && roadHourRow.road_depth_censored);
  const roadSurfaceY = bankY + 4;
  const roadWaterH = roadDepthCm > 0 ? Math.max(6, Math.min(24, roadDepthCm) * 1.15) : 0;

  return (
    <figure className="house-2d-figure">
      <div className="house-2d-stage">
        <svg
          viewBox="0 0 560 300"
          role="img"
          aria-label="ภาพตัดขวาง 2 มิติ แสดงระดับน้ำคลองบางบัว บ้านตัวอย่างสมมติ และผิวถนนในแขวง (POPNIX)"
        >
          {/* Sky background */}
          <rect x="0" y="0" width="560" height="300" fill="#eef4ee" />

          {/* Zone 1: Canal void & bed (X = 0..165, strictly flush with bank wall X = 165..179) */}
          <rect x="0" y={bankY} width="165" height={bedY - bankY} fill="#d7e0dc" />
          <rect x="0" y={bedY} width="165" height={300 - bedY} fill="#64748b" />

          {/* Zone 2: House lot soil (X = 179..415) */}
          <rect x="179" y={bankY} width="236" height={300 - bankY} fill="#d7dfd5" />

          {/* Bank concrete wall (X = 165..179) */}
          <rect x="165" y={bankY - 4} width="14" height={300 - bankY + 4} fill="#889890" />

          {/* Curb separating house lot from main road (X = 415..425) */}
          <rect x="415" y={bankY - 4} width="10" height={300 - bankY + 4} fill="#94a3b8" />

          {/* Zone 3: Main Road asphalt & sub-base (X = 425..560) */}
          <rect x="425" y={roadSurfaceY} width="135" height="12" fill="#334155" />
          <rect x="425" y={roadSurfaceY + 12} width="135" height={300 - (roadSurfaceY + 12)} fill="#cbd5d0" />
          <line x1="445" y1={roadSurfaceY + 6} x2="545" y2={roadSurfaceY + 6} stroke="#facc15" strokeWidth="1.5" strokeDasharray="8 6" />

          {/* Bank crest reference dashed line across canal & house lot */}
          <line x1="6" y1={bankY} x2="415" y2={bankY} stroke="#52645b" strokeWidth="1.5" strokeDasharray="5 4" />
          <text x="410" y={bankY - 7} textAnchor="end" fontSize="10.5" fill="#182a24" fontWeight="650">
            ขอบตลิ่ง (0 ซม.)
          </text>

          {/* Canal water (strictly X = 0..165) */}
          {active && (
            <rect
              x="0"
              y={waterY}
              width="165"
              height={Math.max(4, bedY - waterY)}
              fill={overtopped ? "rgba(13, 148, 136, 0.72)" : "rgba(36, 122, 102, 0.62)"}
            />
          )}

          {/* Overland canal water on house lot ONLY when canal overflows (strictly X = 179..415) */}
          {overtopped && (
            <rect
              x="179"
              y={waterY}
              width="236"
              height={Math.max(3, bankY - waterY)}
              fill="rgba(13, 148, 136, 0.56)"
            />
          )}

          {/* Zone 3: POPNIX Road Standing Water (ONLY when POPNIX signal is ON & depth > 0) */}
          {hasPopnixSignal && roadWaterH > 0 && (
            <g>
              <rect
                x="425"
                y={roadSurfaceY - roadWaterH}
                width="135"
                height={roadWaterH}
                fill={roadCensored ? "rgba(194, 65, 12, 0.68)" : "rgba(217, 119, 6, 0.64)"}
              />
              <rect x="431" y={roadSurfaceY - roadWaterH - 26} width="123" height="21" rx="4" fill={roadCensored ? "#c2410c" : "#b45309"} />
              <text x="492" y={roadSurfaceY - roadWaterH - 12} textAnchor="middle" fontSize="10.5" fill="#ffffff" fontWeight="700">
                น้ำบนถนน: {formatRoadDepthDisplay(roadHourRow)}
              </text>
            </g>
          )}

          {/* Road zone caption */}
          <text x="492" y="232" textAnchor="middle" fontSize="11" fill="#182a24" fontWeight="700">
            ถนนในแขวง (POPNIX)
          </text>
          <text x="492" y="248" textAnchor="middle" fontSize="9.8" fill="#52645b">
            {!hasPopnixSignal
              ? "ไม่มีสัญญาณถนน"
              : roadDepthCm > 0
                ? `พบน้ำ ≥ 10 ซม. (${roadCount10}/6 จุด)`
                : "ไม่พบน้ำขัง (0/6 จุด)"}
          </text>

          {/* Hypothetical 2-story house (centered in Zone 2: X = 212..392) */}
          <g>
            {clampedFloor > 0 && (
              <rect x="212" y={floorY} width="180" height={bankY - floorY} fill="#9ca8a1" />
            )}
            <rect x="212" y={floorY - 104} width="180" height="104" fill="#ffffff" stroke="#52645b" strokeWidth="2" />
            <line x1="212" y1={floorY - 54} x2="392" y2={floorY - 54} stroke="#889890" strokeWidth="2" />
            <polygon points={`202,${floorY - 104} 302,${floorY - 134} 402,${floorY - 104}`} fill="#a35a24" />
            <rect x="232" y={floorY - 88} width="34" height="20" rx="2" fill="#dbeafe" stroke="#52645b" strokeWidth="1.5" />
            <rect x="338" y={floorY - 88} width="34" height="20" rx="2" fill="#dbeafe" stroke="#52645b" strokeWidth="1.5" />
            <rect x="228" y={floorY - 40} width="26" height="40" fill="#e5d5c5" stroke="#52645b" strokeWidth="1.5" />
            <circle cx="378" cy={floorY - 30 * pxPerCm} r="3.8" fill={houseDepthCm >= 30 ? "#dc2626" : "#165144"} />
            <text x="370" y={floorY - 30 * pxPerCm + 3.5} textAnchor="end" fontSize="9.5" fill="#52645b">
              เต้ารับ 30 ซม.
            </text>

            {active && houseDepthCm > 0 && (
              <rect
                x="213"
                y={Math.max(floorY - 52, floorY - houseDepthCm * pxPerCm)}
                width="178"
                height={Math.min(52, houseDepthCm * pxPerCm)}
                fill="rgba(13, 148, 136, 0.58)"
              />
            )}

            <text x="220" y={floorY - 90} fontSize="10" fill="#52645b">ชั้น 2</text>
            <text x="262" y={floorY - 38} fontSize="10.5" fill="#182a24" fontWeight="650">
              บ้านตัวอย่างสมมติ
            </text>
            <text x="262" y={floorY - 25} fontSize="9.5" fill="#52645b">
              พื้นชั้น 1: {clampedFloor >= 0 ? `+${clampedFloor}` : clampedFloor} ซม.
            </text>
          </g>

          {/* Canal label & current reading pill (strictly X = 8..156) */}
          <text x="12" y="262" fontSize="11.5" fill="#ffffff" fontWeight="650">
            คลองบางบัว
          </text>
          {active ? (
            <g>
              <rect x="8" y={Math.max(12, Math.min(224, waterY - 25))} width="150" height="21" rx="4" fill="#165144" />
              <text x="16" y={Math.max(26, Math.min(238, waterY - 11))} fontSize="10.8" fill="#ffffff" fontWeight="650">
                น้ำคลอง: {formatRelativeBankShort(freeboardCm)}
              </text>
            </g>
          ) : (
            <g>
              <rect x="130" y="106" width="280" height="66" rx="8" fill="#ffffff" stroke="#a35a24" strokeWidth="1.5" />
              <text x="270" y="132" textAnchor="middle" fontSize="13.5" fill="#182a24" fontWeight="700">
                {dataStatus === "ANOMALY" ? "เซ็นเซอร์ผิดปกติ — งดแสดงระดับน้ำ" : "ไม่มีข้อมูลระดับน้ำในชั่วโมงนี้"}
              </text>
              <text x="270" y="154" textAnchor="middle" fontSize="11.5" fill="#52645b">
                {activeFixture?.reason_th || "ระบบล็อกภาพจำลองและไม่เดาค่าระดับน้ำเป็น 0"}
              </text>
            </g>
          )}
        </svg>
      </div>

      {hasPopnixSignal && (
        <div className="road-sensor-badge" role="note">
          <strong>จุดตรวจวัดบนถนนจริง (แยกจากแบบจำลองบ้าน):</strong>{" "}
          <span>
            พบน้ำ ≥ 10 ซม. ({roadCount10} จาก 6 จุด · ค่าสูงสุดที่วัดได้ {formatRoadDepthDisplay(roadHourRow)})
          </span>
        </div>
      )}
    </figure>
  );
}
