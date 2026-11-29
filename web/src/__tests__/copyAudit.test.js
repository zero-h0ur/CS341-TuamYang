import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";

const WEB_ROOT = path.resolve(import.meta.dirname, "../..");
const DATA_DIR = path.join(WEB_ROOT, "public/data");
const SRC_DIR = path.join(WEB_ROOT, "src");

function readAllActiveSourceText() {
  const files = [
    "App.jsx",
    "StoryPages.jsx",
    "ExplorePage.jsx",
    "MonthlyPage.jsx",
    "components/StackedTimelineChart.jsx",
    "components/ComparisonSection.jsx",
    "components/House2DCrossSection.jsx",
    "components/MiniContextMap.jsx",
    "components/LatestStatusPanel.jsx",
    "components/LevelGuide.jsx",
    "domain/latestStatus.js",
    "domain/waterLevel.js",
    "domain/glossary.js",
    "services/dataLoader.js",
  ];
  return files
    .map((rel) => fs.readFileSync(path.join(SRC_DIR, rel), "utf-8"))
    .join("\n");
}

describe("Copy & data integrity audit (v5)", () => {
  const srcText = readAllActiveSourceText();
  const meta = JSON.parse(fs.readFileSync(path.join(DATA_DIR, "meta.json"), "utf-8"));
  const comparison = JSON.parse(fs.readFileSync(path.join(DATA_DIR, "comparison.json"), "utf-8"));
  const replayW2 = JSON.parse(fs.readFileSync(path.join(DATA_DIR, "replay_2026_09_30_oct_03.json"), "utf-8"));
  const allJsonText = JSON.stringify({ meta, comparison, replayW2 });

  it("never uses forbidden phrase 'คนละพายุ', 'ครอบคลุม 92%', or 'พลาด 37 ชม.'", () => {
    expect(srcText).not.toContain("คนละพายุ");
    expect(allJsonText).not.toContain("คนละพายุ");
    expect(srcText).not.toContain("ครอบคลุม 92%");
    expect(allJsonText).not.toContain("ครอบคลุม 92%");
    expect(srcText).not.toContain("พลาด 37");
    expect(allJsonText).not.toContain("พลาด 37");
  });

  it("never claims Station 1 is inside แขวงอนุสาวรีย์", () => {
    expect(meta.scope.station_location_note).toContain("อยู่ติดแนวแขวงอนุสาวรีย์");
    expect(meta.scope.station_location_note).toContain("เสนานิคม");
    expect(meta.scope.station_location_note).not.toContain("อยู่ในแขวงอนุสาวรีย์");
    expect(srcText).not.toContain("สถานีตั้งอยู่ในแขวงอนุสาวรีย์");
  });

  it("never uses 'ต่อเนื่อง' for Window 2 opening when continuity gap exists", () => {
    expect(comparison.continuity_audit.is_strictly_continuous).toBe(false);
    expect(comparison.continuity_audit.w2_opening_phrase).toBe("น้ำถึงริมตลิ่งอยู่แล้วตั้งแต่ต้นช่วง");
    expect(replayW2.milestones[0].title_th).toBe("น้ำถึงริมตลิ่งอยู่แล้วตั้งแต่ต้นช่วง");
    expect(replayW2.milestones[0].title_th).not.toContain("ต่อเนื่อง");
  });

  it("has no combined row in comparison.json", () => {
    expect(comparison.has_combined_row).toBe(false);
    expect(comparison.windows).toHaveLength(2);
  });

  it("never uses bare 'ที่อนุสาวรีย์' without 'แขวงอนุสาวรีย์ เขตบางเขน'", () => {
    expect(srcText).not.toContain("ที่อนุสาวรีย์");
  });

  it("gates dev_fixtures behind DEV and ?debug=1", () => {
    const loaderSrc = fs.readFileSync(path.join(SRC_DIR, "services/dataLoader.js"), "utf-8");
    expect(loaderSrc).toContain("import.meta.env.DEV");
    expect(loaderSrc).toContain('get("debug") === "1"');
  });

  it("always renders censored road sensor depth as >= 20 cm and excludes tunnel TN.BKA.01", () => {
    for (const h of replayW2.timeline) {
      if (h.road_depth_censored) {
        expect(h.max_road_depth_display).toBe("≥ 20 ซม.");
      }
      expect(h.wet_sensor_codes).not.toContain("TN.BKA.01");
    }
  });
});
