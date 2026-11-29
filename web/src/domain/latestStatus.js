import { classifyTierFromMeta } from "./riskEvaluator.js";

/** 0 = Sunday, for a YYYY-MM-DD calendar date (no timezone shift). */
export function weekdayOf(dt) {
  const [y, m, d] = dt.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay();
}

/** Canal level change (cm) within 24 h that still counts as "steady". */
export const STEADY_BAND_CM = 5;

const TIER_TONE = Object.freeze({
  CRITICAL_OVERFLOW: "over",
  HIGH_ALERT: "high",
  WATCH: "watch",
  NORMAL: "normal",
});

/** Visual tone for a canal risk tier id (colour is always paired with the tier label). */
export function toneForTier(tierId) {
  return TIER_TONE[tierId] || "none";
}

function isNum(v) {
  return v !== null && v !== undefined && Number.isFinite(Number(v));
}

/**
 * Road depth bands built only from meta.road_flood_definition
 * (wet_cm, flood_cm, censor_ceiling_cm). No new thresholds are introduced here.
 */
export function roadBands(roadDef = {}) {
  const wet = Number(roadDef.wet_cm ?? 1);
  const flood = Number(roadDef.flood_cm ?? 10);
  const ceiling = Number(roadDef.censor_ceiling_cm ?? 20);
  return [
    { id: "ceiling", tone: "over", label: `≥ ${ceiling} ซม.`, text: "ถึงเพดานที่เซ็นเซอร์วัดได้ น้ำอาจลึกกว่านี้" },
    { id: "flood", tone: "high", label: `${flood}–${ceiling} ซม.`, text: "นับเป็นถนนมีน้ำขังในการวิเคราะห์" },
    { id: "wet", tone: "watch", label: `${wet}–${flood} ซม.`, text: "มีน้ำบนผิวถนน" },
    { id: "dry", tone: "normal", label: `ต่ำกว่า ${wet} ซม.`, text: "ไม่พบน้ำบนผิวถนน" },
    { id: "none", tone: "none", label: "ไม่มีข้อมูล", text: "เซ็นเซอร์ไม่ส่งค่าหรือถูกคัดออก (ไม่ใช่ 0)" },
  ];
}

/** Classify the deepest usable road reading of an hour into one of roadBands(). */
export function classifyRoadHour(hour, roadDef = {}) {
  if (!hour || Number(hour.road_sensors_usable || 0) <= 0 || !isNum(hour.max_road_depth_cm)) return "none";
  const wet = Number(roadDef.wet_cm ?? 1);
  const flood = Number(roadDef.flood_cm ?? 10);
  const ceiling = Number(roadDef.censor_ceiling_cm ?? 20);
  const depth = Number(hour.max_road_depth_cm);
  if (hour.road_depth_censored || depth >= ceiling) return "ceiling";
  if (depth >= flood) return "flood";
  if (depth >= wet) return "wet";
  return "dry";
}

/**
 * Hours between the newest data hour and `now`.
 * Returns null when either side is missing or the clock is behind the data.
 */
export function hoursSince(latestIso, now = new Date()) {
  if (!latestIso) return null;
  const t = Date.parse(latestIso);
  if (!Number.isFinite(t)) return null;
  const diff = (now.getTime() - t) / 3_600_000;
  return diff < 0 ? null : Math.floor(diff);
}

/** Plain Thai age label, e.g. "ผ่านมา 16 ชั่วโมง" or "ผ่านมา 2 วัน". */
export function formatAge(hours) {
  if (hours === null || hours === undefined) return null;
  if (hours < 1) return "ไม่ถึง 1 ชั่วโมงที่แล้ว";
  if (hours < 48) return `ผ่านมา ${hours} ชั่วโมง`;
  return `ผ่านมา ${Math.floor(hours / 24)} วัน`;
}

/**
 * Canal trend from freeboard (distance below bank, cm). Lower freeboard = higher water.
 * Returns { direction: "rising" | "falling" | "steady", changeCm } or null when a side is missing.
 */
export function canalTrend(nowFreeboardCm, prevFreeboardCm, steadyBandCm = STEADY_BAND_CM) {
  if (!isNum(nowFreeboardCm) || !isNum(prevFreeboardCm)) return null;
  const rise = Number(prevFreeboardCm) - Number(nowFreeboardCm);
  const changeCm = Math.round(Math.abs(rise));
  if (Math.abs(rise) < steadyBandCm) return { direction: "steady", changeCm };
  return { direction: rise > 0 ? "rising" : "falling", changeCm };
}

/**
 * Summarise the newest hour in the monthly archive for the home-page status panel.
 * `monthDoc` must be the month that contains indexDoc.latest_hour_bkk.
 * Missing values stay null (never coerced to 0).
 */
export function summarizeLatest({ indexDoc, monthDoc, meta, now = new Date() }) {
  const timeline = monthDoc?.timeline || [];
  if (!timeline.length) return null;
  const last = timeline[timeline.length - 1];
  const prev24 = timeline.length > 24 ? timeline[timeline.length - 25] : null;
  const roadDef = meta?.road_flood_definition || {};

  const tier = classifyTierFromMeta(last.min_freeboard_cm, meta?.risk_tiers || [], last.data_status);
  const day = (monthDoc.daily_summary || []).find((d) => d.dt === last.dt) || null;

  const last24 = timeline.slice(-24);
  const rainHours = last24.filter((h) => isNum(h.r1h_mm));
  const rain24 = rainHours.length ? Math.round(rainHours.reduce((s, h) => s + Number(h.r1h_mm), 0) * 10) / 10 : null;

  const ageHours = hoursSince(indexDoc?.latest_hour_bkk || last.ts_bkk, now);

  return {
    latestDt: last.dt,
    latestHour: last.hour,
    latestLabel: indexDoc?.latest_label_th || last.label_th,
    ageHours,
    ageLabel: formatAge(ageHours),
    canal: {
      freeboardCm: isNum(last.min_freeboard_cm) ? Number(last.min_freeboard_cm) : null,
      tierId: tier.id,
      tierLabel: tier.label_th,
      tone: toneForTier(tier.id),
      prevFreeboardCm: prev24 && isNum(prev24.min_freeboard_cm) ? Number(prev24.min_freeboard_cm) : null,
      trend: canalTrend(last.min_freeboard_cm, prev24?.min_freeboard_cm),
    },
    road: {
      usable: Number(last.road_sensors_usable || 0),
      wetCount: Number(last.road_sensors_wet_count || 0),
      band: classifyRoadHour(last, roadDef),
      display: last.max_road_depth_display ?? null,
      dayMaxCm: day && isNum(day.max_road_depth_cm) ? Number(day.max_road_depth_cm) : null,
      dayCensored: Boolean(day?.road_depth_censored),
    },
    rain24,
    traffy: day
      ? { dt: day.dt, label: day.label_th, available: Boolean(day.traffy_available), flood: day.flood_reports, total: day.total_reports }
      : null,
  };
}
