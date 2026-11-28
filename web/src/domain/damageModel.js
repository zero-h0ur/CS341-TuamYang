import { canDriveSceneAndTier } from "./dataStatus.js";

/**
 * Hypothetical reference heights (cm above ground floor) for the 3D example house.
 * Explicitly NOT derived from per-house survey data.
 */
export const HYPOTHETICAL_ASSETS = Object.freeze([
  {
    id: "rug",
    nameTh: "พรมปูพื้น / ของวางบนพื้น",
    riskStartCm: 5,
    damageStartCm: 10,
    heightLabelTh: "สมมติ 5–10 ซม.",
  },
  {
    id: "door",
    nameTh: "ประตูไม้หน้าบ้าน / วงกบ",
    riskStartCm: 10,
    damageStartCm: 20,
    heightLabelTh: "สมมติ 10–20 ซม.",
  },
  {
    id: "table",
    nameTh: "โต๊ะกลาง / ชั้นวางทีวี",
    riskStartCm: 15,
    damageStartCm: 30,
    heightLabelTh: "สมมติ 15–30 ซม.",
  },
  {
    id: "sofa",
    nameTh: "โซฟาห้องนั่งเล่น",
    riskStartCm: 20,
    damageStartCm: 40,
    heightLabelTh: "สมมติ 20–40 ซม.",
  },
  {
    id: "outlet",
    nameTh: "เต้ารับไฟฟ้าชั้น 1 (ตำแหน่งล่างสมมติ 30 ซม.)",
    riskStartCm: 25,
    damageStartCm: 30,
    heightLabelTh: "สมมติ 30 ซม.",
    isElectrical: true,
  },
  {
    id: "appliance",
    nameTh: "เครื่องใช้ไฟฟ้าชั้นล่าง (ตู้เย็น / ทีวี)",
    riskStartCm: 30,
    damageStartCm: 50,
    heightLabelTh: "สมมติ 30–50 ซม.",
    isElectrical: true,
  },
]);

/**
 * Compute hypothetical water depth inside ground floor (cm).
 *
 * Physical guard: when freeboardCm > 0, canal water has NOT overtopped the bank,
 * so waterDepthInHouseCm MUST be 0 even if floorAboveBankCm < 0.
 * When freeboardCm <= 0, waterDepthInHouseCm = max(0, -freeboardCm - floorAboveBankCm).
 */
export function computeHouseWaterDepthCm(freeboardCm, floorAboveBankCm = 20) {
  if (
    freeboardCm === null ||
    freeboardCm === undefined ||
    !Number.isFinite(Number(freeboardCm))
  ) {
    return null;
  }
  const fb = Number(freeboardCm);
  const floorOffset = Number.isFinite(Number(floorAboveBankCm)) ? Number(floorAboveBankCm) : 0;

  if (fb > 0) {
    return 0;
  }
  const rawDepth = -fb - floorOffset;
  return rawDepth > 0 ? Math.round(rawDepth * 10) / 10 : 0;
}

/**
 * Evaluate hypothetical house asset impact & soft readiness guidance.
 */
export function evaluateHypotheticalHouse({
  freeboardCm,
  floorAboveBankCm = 20,
  dataStatus = "NORMAL",
}) {
  if (!canDriveSceneAndTier(dataStatus)) {
    return {
      active: false,
      waterDepthInHouseCm: null,
      assets: HYPOTHETICAL_ASSETS.map((a) => ({ ...a, status: "unknown" })),
      readinessNotes: [],
    };
  }

  const depthCm = computeHouseWaterDepthCm(freeboardCm, floorAboveBankCm);
  if (depthCm === null) {
    return {
      active: false,
      waterDepthInHouseCm: null,
      assets: HYPOTHETICAL_ASSETS.map((a) => ({ ...a, status: "unknown" })),
      readinessNotes: [],
    };
  }

  const assets = HYPOTHETICAL_ASSETS.map((asset) => {
    let status = "safe";
    if (depthCm >= asset.damageStartCm) {
      status = "submerged";
    } else if (depthCm >= asset.riskStartCm) {
      status = "at_risk";
    }
    return { ...asset, status };
  });

  const readinessNotes = [];
  if (freeboardCm > 50) {
    readinessNotes.push("น้ำในคลองยังไม่ล้น (ยังห่างขอบตลิ่งมากกว่า 50 ซม.) — พื้นบ้านตัวอย่างยังแห้ง");
  } else if (freeboardCm > 0) {
    readinessNotes.push("น้ำในคลองยังไม่ล้น แต่ระดับน้ำใกล้ถึงขอบตลิ่งแล้ว (เหลือไม่เกิน 50 ซม.) — อาจพิจารณาเตรียมอุปกรณ์กั้นน้ำและตรวจสอบจุดต่ำรอบบ้าน");
  } else if (depthCm === 0) {
    readinessNotes.push("น้ำล้นสันตลิ่งแล้ว แต่ยังไม่ถึงระดับพื้นบ้านตัวอย่างที่ตั้งไว้ — ควรติดตามแนวโน้มและย้ายของวางบนลานหน้าบ้าน");
  } else if (depthCm < 25) {
    readinessNotes.push("น้ำในแบบจำลองเข้าท่วมพื้นชั้น 1 ระดับตื้น (< 25 ซม.) — อาจพิจารณาเก็บพรม ของวางพื้น และปลั๊กพ่วงขึ้นที่สูง");
  } else if (depthCm < 50) {
    readinessNotes.push("น้ำในแบบจำลองเข้าใกล้/ถึงระดับเต้ารับล่างสมมติ (30 ซม.) — ควรระมัดระวังความปลอดภัยด้านไฟฟ้าและพิจารณาตัดไฟชั้นล่างหากเกิดขึ้นจริง");
  } else {
    readinessNotes.push("น้ำในแบบจำลองท่วมชั้น 1 สูง ≥ 50 ซม. — เฟอร์นิเจอร์และเครื่องใช้ไฟฟ้าชั้นล่างส่วนใหญ่จมน้ำ ควรใช้ชั้น 2 เป็นพื้นที่พักคอยในสถานการณ์จริง");
  }

  return {
    active: true,
    waterDepthInHouseCm: depthCm,
    assets,
    readinessNotes,
  };
}
