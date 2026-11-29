import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import {
  canalTrend,
  classifyRoadHour,
  formatAge,
  hoursSince,
  roadBands,
  summarizeLatest,
  toneForTier,
  weekdayOf,
} from "../domain/latestStatus.js";

const DATA_DIR = path.resolve(import.meta.dirname, "../../public/data");
const readJson = (rel) => JSON.parse(fs.readFileSync(path.join(DATA_DIR, rel), "utf-8"));

const ROAD_DEF = { wet_cm: 1, flood_cm: 10, censor_ceiling_cm: 20 };

describe("latest status helpers", () => {
  it("reports age in hours, then days, and hides it when the clock is behind the data", () => {
    const now = new Date("2026-11-29T15:00:00+07:00");
    expect(hoursSince("2026-11-28T23:00:00+07:00", now)).toBe(16);
    expect(hoursSince("2026-11-30T00:00:00+07:00", now)).toBeNull();
    expect(hoursSince(null, now)).toBeNull();
    expect(formatAge(16)).toBe("ผ่านมา 16 ชั่วโมง");
    expect(formatAge(50)).toBe("ผ่านมา 2 วัน");
    expect(formatAge(null)).toBeNull();
  });

  it("reads canal trend from freeboard (lower freeboard means higher water)", () => {
    expect(canalTrend(96, 94.3)).toEqual({ direction: "steady", changeCm: 2 });
    expect(canalTrend(40, 60)).toEqual({ direction: "rising", changeCm: 20 });
    expect(canalTrend(80, 60)).toEqual({ direction: "falling", changeCm: 20 });
    expect(canalTrend(null, 60)).toBeNull();
  });

  it("classifies road depth only with the thresholds in road_flood_definition", () => {
    expect(classifyRoadHour({ road_sensors_usable: 6, max_road_depth_cm: 0 }, ROAD_DEF)).toBe("dry");
    expect(classifyRoadHour({ road_sensors_usable: 6, max_road_depth_cm: 5 }, ROAD_DEF)).toBe("wet");
    expect(classifyRoadHour({ road_sensors_usable: 6, max_road_depth_cm: 12 }, ROAD_DEF)).toBe("flood");
    expect(classifyRoadHour({ road_sensors_usable: 6, max_road_depth_cm: 20, road_depth_censored: true }, ROAD_DEF)).toBe("ceiling");
    expect(classifyRoadHour({ road_sensors_usable: 0, max_road_depth_cm: null }, ROAD_DEF)).toBe("none");
    expect(roadBands(ROAD_DEF).map((b) => b.label)).toEqual([
      "≥ 20 ซม.", "10–20 ซม.", "1–10 ซม.", "ต่ำกว่า 1 ซม.", "ไม่มีข้อมูล",
    ]);
  });

  it("places calendar days on the right weekday (Sunday = 0)", () => {
    expect(weekdayOf("2026-11-01")).toBe(0);
    expect(weekdayOf("2026-10-01")).toBe(4);
    expect(weekdayOf("2026-09-29")).toBe(2);
  });

  it("maps tiers to tones and falls back to neutral for missing data", () => {
    expect(toneForTier("CRITICAL_OVERFLOW")).toBe("over");
    expect(toneForTier("WATCH")).toBe("watch");
    expect(toneForTier("NO_TELEMETRY")).toBe("none");
  });

  it("summarises the newest exported hour without inventing values", () => {
    const meta = readJson("meta.json");
    const indexDoc = readJson("monthly/index.json");
    const monthDoc = readJson(`monthly/${indexDoc.latest_hour_bkk.slice(0, 7)}.json`);
    const s = summarizeLatest({ indexDoc, monthDoc, meta, now: new Date(indexDoc.latest_hour_bkk) });
    const last = monthDoc.timeline[monthDoc.timeline.length - 1];

    expect(s.latestDt).toBe(last.dt);
    expect(s.latestHour).toBe(last.hour);
    expect(s.canal.freeboardCm).toBe(last.min_freeboard_cm);
    expect(s.canal.tierId).toBe(last.risk_tier);
    expect(s.road.usable).toBe(last.road_sensors_usable);
    expect(s.ageLabel).toBe("ไม่ถึง 1 ชั่วโมงที่แล้ว");
  });

  it("keeps missing canal and rain readings as null", () => {
    const meta = readJson("meta.json");
    const hour = (h) => ({ dt: "2026-12-01", hour: h, label_th: `1 ธ.ค. ${h}:00`, min_freeboard_cm: null,
      data_status: "NO_DATA", r1h_mm: null, road_sensors_usable: 0, max_road_depth_cm: null });
    const monthDoc = { timeline: [hour(0), hour(1)], daily_summary: [{ dt: "2026-12-01", label_th: "1 ธ.ค.", traffy_available: false, flood_reports: 0, total_reports: 0 }] };
    const s = summarizeLatest({ indexDoc: {}, monthDoc, meta });
    expect(s.canal.freeboardCm).toBeNull();
    expect(s.canal.tone).toBe("none");
    expect(s.rain24).toBeNull();
    expect(s.road.band).toBe("none");
    expect(s.traffy.available).toBe(false);
  });
});
