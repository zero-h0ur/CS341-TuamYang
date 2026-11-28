/**
 * Static-first JSON data loader.
 * Reads pre-exported JSON bundles from /data/*.json.
 * Never calls Traffy API or ThaiWater live API from the browser.
 * Dev fixtures are only loaded when import.meta.env.DEV is true.
 */

async function fetchJson(relativePath) {
  const url = `${import.meta.env.BASE_URL}data/${relativePath}`;
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`โหลดข้อมูลไม่สำเร็จ (${res.status}): ${relativePath}`);
  }
  return res.json();
}

export async function loadStaticBundle() {
  const [meta, station, replay, khwaengMap] = await Promise.all([
    fetchJson("meta.json"),
    fetchJson("station.json"),
    fetchJson("replay_2026_09.json"),
    fetchJson("khwaeng_map.json"),
  ]);

  let devFixtures = null;
  if (import.meta.env.DEV) {
    try {
      devFixtures = await fetchJson("dev_fixtures.json");
    } catch {
      devFixtures = null;
    }
  }

  return { meta, station, replay, khwaengMap, devFixtures };
}
