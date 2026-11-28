import { describe, expect, it } from "vitest";
import {
  formatRelativeBankLevel,
  formatRelativeBankShort,
  formatRoadDepthDisplay,
  formatRoadSensorSummary,
  freeboardToRelativeBankCm,
  relativeBankToFreeboardCm,
} from "../domain/waterLevel.js";

describe("waterLevel sign conversion & plain-Thai formatting", () => {
  it("converts negative freeboard (overflow) to positive relative bank level", () => {
    expect(freeboardToRelativeBankCm(-62.4)).toBe(62.4);
    expect(freeboardToRelativeBankCm(0)).toBe(0);
    expect(freeboardToRelativeBankCm(31.2)).toBe(-31.2);
    expect(freeboardToRelativeBankCm(null)).toBeNull();
  });

  it("round-trips relativeBankToFreeboardCm cleanly", () => {
    expect(relativeBankToFreeboardCm(40)).toBe(-40);
    expect(relativeBankToFreeboardCm(-30)).toBe(30);
    expect(relativeBankToFreeboardCm(0)).toBe(0);
    expect(relativeBankToFreeboardCm(undefined)).toBeNull();
  });

  it("formats integer-rounded relative bank levels in plain Thai", () => {
    expect(formatRelativeBankShort(-62.4)).toBe("+62 ซม.");
    expect(formatRelativeBankShort(0)).toBe("0 ซม.");
    expect(formatRelativeBankShort(31.2)).toBe("-31 ซม.");
    expect(formatRelativeBankShort(null)).toBe("ไม่มีข้อมูล");

    expect(formatRelativeBankLevel(-62.4)).toBe("น้ำคลองล้นตลิ่งแล้ว (+62 ซม.)");
    expect(formatRelativeBankLevel(0)).toBe("น้ำคลองปริ่มขอบตลิ่ง (0 ซม.)");
    expect(formatRelativeBankLevel(31.2)).toBe("น้ำในคลองยังไม่ล้น (ต่ำกว่าขอบตลิ่ง 31 ซม.)");
  });

  it("always formats censored road depth as >= 20 cm and uses exact road-sensor phrasing", () => {
    const censoredHour = {
      road_sensors_usable: 6,
      road_sensors_wet_count: 3,
      road_sensors_wet_10cm_count: 2,
      max_road_depth_cm: 20,
      road_depth_censored: true,
    };
    expect(formatRoadDepthDisplay(censoredHour)).toBe("≥ 20 ซม.");
    expect(formatRoadSensorSummary(censoredHour, 6)).toBe(
      "จุดตรวจวัดบนถนนพบน้ำ ≥ 10 ซม. (2 จาก 6 จุด · สูงสุด ≥ 20 ซม.)"
    );
  });
});
