/**
 * Static-first JSON data loader.
 * Reads pre-exported JSON bundles from /data/*.json.
 * Never calls Traffy API, POPNIX API, or ThaiWater live API from the browser.
 * Dev fixtures are ONLY loaded in DEV mode when `?debug=1` is present in the URL.
 */

async function fetchJson(relativePath) {
  const url = `${import.meta.env.BASE_URL}data/${relativePath}`;
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`โหลดข้อมูลไม่สำเร็จ (${res.status}): ${relativePath}`);
  }
  return res.json();
}

export function isDebugFixtureEnabled(search = typeof window !== "undefined" ? window.location.search : "") {
  return Boolean(import.meta.env.DEV && new URLSearchParams(search).get("debug") === "1");
}

export async function loadMonthlyIndex() {
  return fetchJson("monthly/index.json");
}

export async function loadMonthData(monthId) {
  if (!/^\d{4}-\d{2}$/.test(monthId)) {
    throw new Error(`รูปแบบเดือนไม่ถูกต้อง: ${monthId}`);
  }
  return fetchJson(`monthly/${monthId}.json`);
}

export async function loadStaticBundle() {
  const [meta, station, replayW1, replayW2, comparison, khwaengMap] = await Promise.all([
    fetchJson("meta.json"),
    fetchJson("station.json"),
    fetchJson("replay_2026_09.json"),
    fetchJson("replay_2026_09_30_oct_03.json"),
    fetchJson("comparison.json"),
    fetchJson("khwaeng_map.json"),
  ]);

  let devFixtures = null;
  if (import.meta.env.DEV && new URLSearchParams(window.location.search).get("debug") === "1") {
    try {
      devFixtures = await fetchJson("dev_fixtures.json");
    } catch {
      devFixtures = null;
    }
  }

  return {
    meta,
    station,
    replay: replayW1,
    replays: {
      sep24_26: replayW1,
      sep30_oct03: replayW2,
    },
    comparison,
    khwaengMap,
    devFixtures,
  };
}
