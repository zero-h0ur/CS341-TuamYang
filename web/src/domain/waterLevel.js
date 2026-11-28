/**
 * Single source of truth for canal water level sign conversion and plain-Thai formatting.
 *
 * Raw pipeline / exported JSON uses `min_freeboard_cm = (bank_msl - water_msl) * 100`:
 *   - freeboardCm < 0  => water is ABOVE bank (overflow)
 *   - freeboardCm === 0 => water is AT bank crest
 *   - freeboardCm > 0  => water is BELOW bank
 *
 * Public UI displays `relativeBankCm = -freeboardCm` rounded to whole integers:
 *   - "+62 ซม." => สูงกว่าริมตลิ่ง 62 ซม.
 *   - "0 ซม."   => เสมอริมตลิ่ง
 *   - "-31 ซม." => ต่ำกว่าริมตลิ่ง 31 ซม.
 */

export function freeboardToRelativeBankCm(freeboardCm) {
  if (freeboardCm === null || freeboardCm === undefined || !Number.isFinite(Number(freeboardCm))) {
    return null;
  }
  const val = -Number(freeboardCm);
  return Object.is(val, -0) ? 0 : val;
}

export function relativeBankToFreeboardCm(relativeBankCm) {
  if (relativeBankCm === null || relativeBankCm === undefined || !Number.isFinite(Number(relativeBankCm))) {
    return null;
  }
  const val = -Number(relativeBankCm);
  return Object.is(val, -0) ? 0 : val;
}

export function formatRelativeBankShort(freeboardCm) {
  const rel = freeboardToRelativeBankCm(freeboardCm);
  if (rel === null) return "ไม่มีข้อมูล";
  const rounded = Math.round(rel);
  if (rounded > 0) return `+${rounded} ซม.`;
  if (rounded < 0) return `${rounded} ซม.`;
  return "0 ซม.";
}

export function formatRelativeBankLevel(freeboardCm) {
  const rel = freeboardToRelativeBankCm(freeboardCm);
  if (rel === null) return "ไม่มีข้อมูลระดับน้ำ";
  const rounded = Math.round(rel);
  if (rounded > 0) return `น้ำคลองล้นตลิ่งแล้ว (+${rounded} ซม.)`;
  if (rounded < 0) return `น้ำในคลองยังไม่ล้น (ต่ำกว่าขอบตลิ่ง ${Math.abs(rounded)} ซม.)`;
  return "น้ำคลองปริ่มขอบตลิ่ง (0 ซม.)";
}

export function formatRoadDepthDisplay(hourRow) {
  if (!hourRow) return "—";
  if (hourRow.road_depth_censored) return "≥ 20 ซม.";
  if (hourRow.max_road_depth_display) return hourRow.max_road_depth_display;
  if (hourRow.max_road_depth_cm === null || hourRow.max_road_depth_cm === undefined) return "—";
  return `${Math.round(Number(hourRow.max_road_depth_cm))} ซม.`;
}

export function formatRoadSensorSummary(hourRow, totalSensors = 6) {
  if (!hourRow || hourRow.road_sensors_usable === 0) {
    return "ไม่มีข้อมูลจุดตรวจวัดบนถนนในช่วงนี้";
  }
  const n10 = Number(hourRow.road_sensors_wet_10cm_count || 0);
  const nWet = Number(hourRow.road_sensors_wet_count || 0);
  if (n10 > 0) {
    return `จุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม. (${n10} จาก ${totalSensors} จุด · สูงสุด ${formatRoadDepthDisplay(hourRow)})`;
  }
  if (nWet > 0) {
    return `จุดตรวจวัดบนถนนพบน้ำ 1–9 ซม. (${nWet} จาก ${totalSensors} จุด · สูงสุด ${formatRoadDepthDisplay(hourRow)})`;
  }
  return `จุดตรวจวัดบนถนนไม่พบน้ำขัง (0 จาก ${totalSensors} จุด)`;
}
