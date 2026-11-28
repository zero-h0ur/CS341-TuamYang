import { DATA_STATUSES, canDriveSceneAndTier } from "./dataStatus.js";

/**
 * Classify freeboard (cm) strictly using risk_tiers exported in meta.json
 * (single source of truth shared with src/curated/builder.py).
 */
export function classifyTierFromMeta(freeboardCm, riskTiers = [], dataStatus = DATA_STATUSES.NORMAL) {
  const byId = Object.fromEntries(riskTiers.map((t) => [t.id, t]));

  if (dataStatus === DATA_STATUSES.ANOMALY) {
    return byId.SUSPECT_DATUM || {
      id: "SUSPECT_DATUM",
      label_th: "เซ็นเซอร์ผิดปกติ",
      range_th: "ใช้ประเมินระยะพ้นตลิ่งไม่ได้",
      color: "#7c3aed",
      is_telemetry_tier: false,
    };
  }

  if (
    dataStatus === DATA_STATUSES.NO_DATA ||
    freeboardCm === null ||
    freeboardCm === undefined ||
    !Number.isFinite(Number(freeboardCm))
  ) {
    return byId.NO_TELEMETRY || {
      id: "NO_TELEMETRY",
      label_th: "ไม่มีข้อมูลระดับน้ำ",
      range_th: "ไม่มีสัญญาณโทรมาตรในชั่วโมงนั้น",
      color: "#64748b",
      is_telemetry_tier: false,
    };
  }

  const fbMeters = Number(freeboardCm) / 100.0;

  for (const tier of riskTiers) {
    if (!tier.is_telemetry_tier) continue;
    const minOk =
      tier.min_freeboard_m === null || tier.min_freeboard_m === undefined
        ? true
        : tier.min_inclusive
          ? fbMeters >= tier.min_freeboard_m
          : fbMeters > tier.min_freeboard_m;
    const maxOk =
      tier.max_freeboard_m === null || tier.max_freeboard_m === undefined
        ? true
        : tier.max_inclusive
          ? fbMeters <= tier.max_freeboard_m
          : fbMeters < tier.max_freeboard_m;

    if (minOk && maxOk) {
      return tier;
    }
  }

  return byId.NO_TELEMETRY || {
    id: "NO_TELEMETRY",
    label_th: "ไม่มีข้อมูลระดับน้ำ",
    range_th: "",
    color: "#64748b",
    is_telemetry_tier: false,
  };
}

/**
 * Format evidence summary for a tier in past tense, respecting has_enough_n.
 */
export function formatTierEvidence(tierId, tierSummaryMap, scope) {
  const khwaeng = scope?.khwaeng || "";
  const stats = tierSummaryMap?.[tierId];
  if (!stats) {
    return {
      hasEnoughN: false,
      headlineTh: "ไม่มีข้อมูลสถิติสำหรับระดับนี้",
      detailTh: "",
    };
  }

  if (tierId === "NO_TELEMETRY" || tierId === "SUSPECT_DATUM") {
    return {
      hasEnoughN: false,
      headlineTh: "ไม่มีข้อมูลระดับน้ำที่ใช้งานได้ในชั่วโมงนี้",
      detailTh: `ในเหตุการณ์ 24–26 ก.ย. 2569 พบชั่วโมงที่ไม่มีสัญญาณ ${stats.hours_total} ชม. (รายงาน ${stats.flood_reports}/${stats.total_reports}) — แยกออกจากสถิติล้น/ไม่ล้นตลิ่ง`,
    };
  }

  const nStr = `n = ${stats.flood_reports}/${stats.total_reports} รายงาน, ${stats.hours_total} ชม. (มี 0 รายงาน ${stats.hours_zero_reports} ชม.)`;

  if (!stats.has_enough_n) {
    return {
      hasEnoughN: false,
      headlineTh: `ยังสรุปไม่ได้ (${nStr})`,
      detailTh: `ในเหตุการณ์ 24–26 ก.ย. 2569 ที่แขวง${khwaeng} ระดับนี้มีจำนวนรายงานต่ำกว่าเกณฑ์ขั้นต่ำ จึงไม่นำสัดส่วนร้อยละมาสรุป และแยกผลของระดับน้ำออกจากผลของพายุไม่ได้`,
    };
  }

  return {
    hasEnoughN: true,
    headlineTh: `สัดส่วนคำร้องน้ำท่วม ${stats.flood_ratio_pct}% (${nStr})`,
    detailTh: `ในเหตุการณ์ 24–26 ก.ย. 2569 ที่แขวง${khwaeng} ช่วงที่ระดับน้ำอยู่ในเกณฑ์นี้มีคำร้องน้ำท่วม ${stats.flood_reports} จากทั้งหมด ${stats.total_reports} รายงาน (ไม่แน่ชัด ${stats.uncertain_reports}) — แยกผลของระดับน้ำออกจากผลของพายุไม่ได้`,
  };
}

/**
 * Compare current freeboard (cm) against 1-23 Sep 2026 baseline percentiles.
 */
export function describeBaselineComparison(freeboardCm, baseline, dataStatus) {
  if (!canDriveSceneAndTier(dataStatus) || freeboardCm === null || freeboardCm === undefined || !baseline?.freeboard_cm) {
    return "ไม่สามารถเทียบกับช่วงอ้างอิง 1–23 ก.ย. 2569 ได้เนื่องจากไม่มีค่าระดับน้ำที่ใช้งานได้";
  }
  const { p10, p25, p50, p90 } = baseline.freeboard_cm;
  const fb = Number(freeboardCm);
  if (fb < 0) {
    return `ล้นตลิ่ง (${fb.toFixed(1)} ซม.) — ต่ำกว่าค่ากลางช่วงอ้างอิง 1–23 ก.ย. 2569 (P50 = +${p50} ซม., n = ${baseline.n_readings.toLocaleString()} ช่อง 10 นาที) อย่างมาก`;
  }
  if (fb < p10) {
    return `ระยะพ้นตลิ่ง +${fb.toFixed(1)} ซม. ต่ำกว่าเปอร์เซ็นไทล์ที่ 10 ของช่วงอ้างอิง 1–23 ก.ย. 2569 (P10 = +${p10} ซม., P50 = +${p50} ซม.)`;
  }
  if (fb < p25) {
    return `ระยะพ้นตลิ่ง +${fb.toFixed(1)} ซม. อยู่ระหว่าง P10 (+${p10} ซม.) ถึง P25 (+${p25} ซม.) ของช่วงอ้างอิง 1–23 ก.ย. 2569`;
  }
  if (fb <= p90) {
    return `ระยะพ้นตลิ่ง +${fb.toFixed(1)} ซม. อยู่ในช่วงปกติของช่วงอ้างอิง 1–23 ก.ย. 2569 (P25 = +${p25} ถึง P90 = +${p90} ซม., P50 = +${p50} ซม.)`;
  }
  return `ระยะพ้นตลิ่ง +${fb.toFixed(1)} ซม. สูงกว่า P90 (+${p90} ซม.) ของช่วงอ้างอิง 1–23 ก.ย. 2569 (ระดับน้ำต่ำกว่าปกติ)`;
}
