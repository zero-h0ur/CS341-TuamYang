import { describe, it, expect } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { classifyTierFromMeta, formatTierEvidence } from "../domain/riskEvaluator.js";
import { DATA_STATUSES, canDriveSceneAndTier, resolveDataStatus } from "../domain/dataStatus.js";

const dataDir = path.resolve(process.cwd(), "public/data");
const meta = JSON.parse(fs.readFileSync(path.join(dataDir, "meta.json"), "utf-8"));
const replay = JSON.parse(fs.readFileSync(path.join(dataDir, "replay_2026_09.json"), "utf-8"));

describe("riskEvaluator — real meta.json thresholds & data statuses", () => {
  it("classifies exact real tier boundaries (+100 / +50 / 0 cm) from meta.json", () => {
    const tiers = meta.risk_tiers;
    expect(classifyTierFromMeta(150, tiers).id).toBe("NORMAL");
    expect(classifyTierFromMeta(100.1, tiers).id).toBe("NORMAL");
    expect(classifyTierFromMeta(100, tiers).id).toBe("WATCH");
    expect(classifyTierFromMeta(50.1, tiers).id).toBe("WATCH");
    expect(classifyTierFromMeta(50, tiers).id).toBe("HIGH_ALERT");
    expect(classifyTierFromMeta(0.1, tiers).id).toBe("HIGH_ALERT");
    expect(classifyTierFromMeta(0, tiers).id).toBe("CRITICAL_OVERFLOW");
    expect(classifyTierFromMeta(-0.1, tiers).id).toBe("CRITICAL_OVERFLOW");
    expect(classifyTierFromMeta(-100, tiers).id).toBe("CRITICAL_OVERFLOW");
  });

  it("never computes flood tier or drives 3D for ANOMALY or NO_DATA", () => {
    const tiers = meta.risk_tiers;
    expect(canDriveSceneAndTier(DATA_STATUSES.NORMAL)).toBe(true);
    expect(canDriveSceneAndTier(DATA_STATUSES.ANOMALY)).toBe(false);
    expect(canDriveSceneAndTier(DATA_STATUSES.NO_DATA)).toBe(false);

    expect(classifyTierFromMeta(-60, tiers, DATA_STATUSES.ANOMALY).id).toBe("SUSPECT_DATUM");
    expect(classifyTierFromMeta(-60, tiers, DATA_STATUSES.NO_DATA).id).toBe("NO_TELEMETRY");
    expect(classifyTierFromMeta(null, tiers, DATA_STATUSES.NORMAL).id).toBe("NO_TELEMETRY");

    expect(resolveDataStatus({ usableForFreeboard: false, minFreeboardM: -0.5 })).toBe("ANOMALY");
    expect(resolveDataStatus({ usableForFreeboard: true, minFreeboardM: null })).toBe("NO_DATA");
    expect(resolveDataStatus({ usableForFreeboard: true, minFreeboardM: 0.2 })).toBe("NORMAL");
  });

  it("respects has_enough_n and outputs inconclusive text when n is below threshold", () => {
    const ovEv = formatTierEvidence("CRITICAL_OVERFLOW", replay.tier_summary, meta.scope);
    expect(ovEv.hasEnoughN).toBe(true);
    expect(ovEv.headlineTh).toContain("88.68%");
    expect(ovEv.headlineTh).toContain("141/159");
    expect(ovEv.detailTh).toContain("แยกผลของระดับน้ำออกจากผลของพายุไม่ได้");

    const watchEv = formatTierEvidence("WATCH", replay.tier_summary, meta.scope);
    expect(watchEv.hasEnoughN).toBe(false);
    expect(watchEv.headlineTh).toContain("ยังสรุปไม่ได้");
    expect(watchEv.headlineTh).toContain("1/10");

    const highEv = formatTierEvidence("HIGH_ALERT", replay.tier_summary, meta.scope);
    expect(highEv.hasEnoughN).toBe(false);
    expect(highEv.headlineTh).toContain("ยังสรุปไม่ได้");
  });
});
