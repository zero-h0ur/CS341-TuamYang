import { describe, it, expect } from "vitest";
import { computeHouseWaterDepthCm, evaluateHypotheticalHouse } from "../domain/damageModel.js";

describe("damageModel — hypothetical house depth & boundaries", () => {
  it("always returns 0 when freeboard > 0, even if floorAboveBankCm is negative", () => {
    expect(computeHouseWaterDepthCm(150, -20)).toBe(0);
    expect(computeHouseWaterDepthCm(100, -20)).toBe(0);
    expect(computeHouseWaterDepthCm(50, -20)).toBe(0);
    expect(computeHouseWaterDepthCm(10, -20)).toBe(0);
    expect(computeHouseWaterDepthCm(0.1, -20)).toBe(0);
    expect(computeHouseWaterDepthCm(1, 0)).toBe(0);
  });

  it("computes exact depth at boundary values when freeboard <= 0", () => {
    // floorAboveBankCm = 0 (flush with bank)
    expect(computeHouseWaterDepthCm(0, 0)).toBe(0);
    expect(computeHouseWaterDepthCm(-1, 0)).toBe(1);
    expect(computeHouseWaterDepthCm(-10, 0)).toBe(10);
    expect(computeHouseWaterDepthCm(-30, 0)).toBe(30);
    expect(computeHouseWaterDepthCm(-50, 0)).toBe(50);
    expect(computeHouseWaterDepthCm(-100, 0)).toBe(100);

    // floorAboveBankCm = +20 cm (raised 20 cm above bank)
    expect(computeHouseWaterDepthCm(0, 20)).toBe(0);
    expect(computeHouseWaterDepthCm(-10, 20)).toBe(0);
    expect(computeHouseWaterDepthCm(-20, 20)).toBe(0);
    expect(computeHouseWaterDepthCm(-30, 20)).toBe(10);
    expect(computeHouseWaterDepthCm(-50, 20)).toBe(30);
    expect(computeHouseWaterDepthCm(-100, 20)).toBe(80);

    // floorAboveBankCm = +40 cm
    expect(computeHouseWaterDepthCm(-30, 40)).toBe(0);
    expect(computeHouseWaterDepthCm(-50, 40)).toBe(10);
    expect(computeHouseWaterDepthCm(-100, 40)).toBe(60);

    // floorAboveBankCm = -20 cm (house floor 20 cm below bank crest; floods once bank overtops)
    expect(computeHouseWaterDepthCm(0, -20)).toBe(20);
    expect(computeHouseWaterDepthCm(-10, -20)).toBe(30);
  });

  it("evaluates asset status transitions at 10, 20, 30, 50 cm depths", () => {
    const at10 = evaluateHypotheticalHouse({ freeboardCm: -10, floorAboveBankCm: 0 });
    expect(at10.active).toBe(true);
    expect(at10.waterDepthInHouseCm).toBe(10);
    expect(at10.assets.find((a) => a.id === "rug").status).toBe("submerged");
    expect(at10.assets.find((a) => a.id === "door").status).toBe("at_risk");
    expect(at10.assets.find((a) => a.id === "outlet").status).toBe("safe");

    const at30 = evaluateHypotheticalHouse({ freeboardCm: -30, floorAboveBankCm: 0 });
    expect(at30.assets.find((a) => a.id === "outlet").status).toBe("submerged");
    expect(at30.assets.find((a) => a.id === "appliance").status).toBe("at_risk");

    const at50 = evaluateHypotheticalHouse({ freeboardCm: -50, floorAboveBankCm: 0 });
    expect(at50.assets.find((a) => a.id === "appliance").status).toBe("submerged");
  });

  it("blocks evaluation when dataStatus is ANOMALY or NO_DATA", () => {
    const anomaly = evaluateHypotheticalHouse({
      freeboardCm: -60,
      floorAboveBankCm: 0,
      dataStatus: "ANOMALY",
    });
    expect(anomaly.active).toBe(false);
    expect(anomaly.waterDepthInHouseCm).toBeNull();

    const noData = evaluateHypotheticalHouse({
      freeboardCm: null,
      floorAboveBankCm: 0,
      dataStatus: "NO_DATA",
    });
    expect(noData.active).toBe(false);
    expect(noData.waterDepthInHouseCm).toBeNull();
  });
});
