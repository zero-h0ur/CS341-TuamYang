"""Rank Bangkok districts by road-sensor flooding and Traffy flood reports.

Exploratory scan used to pick the study area for the final report. It reads
POPNIX road-sensor frames (one request per day) and Traffy reports for the
same window, then summarises both per district. Source payloads are cached
under work/scan/ so a rerun does not hit the APIs again.

Usage (from the repo root):
    python3 scripts/scan_popnix_districts.py
    python3 scripts/scan_popnix_districts.py --start 2026-09-29 --end 2026-11-27
"""

import argparse
import collections
import csv
import datetime as dt
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.traffy_client import TraffyClient  # noqa: E402
from src.traffy_filter import classify_flood  # noqa: E402

POPNIX = "https://flood.pop.in.th/"
BKK = dt.timezone(dt.timedelta(hours=7))
STEP_MIN = 10
WET_CM = 1


def popnix_get(path, **params):
    url = POPNIX + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": "CS341-TuamYang/1.0 (academic)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def cached(path, fetch):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    data = fetch()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def norm_district(name):
    name = re.sub(r"\s+", "", str(name or ""))
    return re.sub(r"^เขต", "", name) or "?"


def traffy_area(raw):
    """Return (district, subdistrict) from source fields or the address text."""
    address = str(raw.get("address") or "")
    district = raw.get("district") or ""
    sub = raw.get("subdistrict") or ""
    if not district:
        m = re.search(r"เขต\s*([^\s,]+)", address)
        district = m.group(1) if m else ""
    if not sub:
        m = re.search(r"แขวง\s*([^\s,]+)", address)
        sub = m.group(1) if m else ""
    return norm_district(district), re.sub(r"^แขวง", "", str(sub).strip()) or "?"


def scan_sensors(days, cache):
    meta = cached(cache / "popnix_roads_meta.json", lambda: popnix_get("api_roads.php"))
    sensors = {r["code"]: r for r in meta["roads"]}
    stats = collections.defaultdict(lambda: {"wet_min": 0, "max_cm": 0, "episodes": 0,
                                             "longest_min": 0, "stuck_days": 0,
                                             "null_slots": 0, "slots": 0})
    wet_hours = collections.defaultdict(set)  # district -> {(date, hour)}
    for i, day in enumerate(days):
        def fetch(d=day):
            time.sleep(1)  # stay far below the 300 requests/minute limit
            return popnix_get("api_roads.php", frames=1, at=f"{d} 23:59")

        frames = cached(cache / "popnix_frames" / f"dt={day}.json", fetch)
        for code, values in (frames.get("st") or {}).items():
            s = stats[code]
            today = values[1:]
            s["slots"] += len(today)
            s["null_slots"] += sum(v is None for v in today)
            seen = [v for v in today if v is not None]
            if len(seen) >= 0.9 * len(today) and len(set(seen)) == 1 and 0 < seen[0] < 20:
                # Same non-zero value all day is a stuck sensor. A flat 20 cm is the
                # sensor ceiling (water at least that deep), so it is kept.
                s["stuck_days"] += 1
                continue
            run = 0
            for slot, v in enumerate(today):
                if v is not None and v >= WET_CM:
                    s["wet_min"] += STEP_MIN
                    s["max_cm"] = max(s["max_cm"], v)
                    if run == 0:
                        s["episodes"] += 1
                    run += STEP_MIN
                    s["longest_min"] = max(s["longest_min"], run)
                    hour = (slot * STEP_MIN) // 60  # values[1] is 00:00 (t0 is 23:50 of the day before)
                    district = norm_district(sensors.get(code, {}).get("district"))
                    wet_hours[district].add((day, hour))
                else:
                    run = 0
        print(f"  popnix {day} ({i + 1}/{len(days)})", file=sys.stderr)
    return sensors, stats, wet_hours


def scan_traffy(days, cache):
    """Count flood-classified Traffy reports per district for the BKK window."""
    first, last = days[0], days[-1]
    client = TraffyClient()
    counts = collections.Counter()
    flood = collections.Counter()
    flood_sub = collections.Counter()
    flood_times = collections.defaultdict(list)
    utc_day = first - dt.timedelta(days=1)
    while utc_day <= last:
        path = cache / "traffy_counts" / f"utc={utc_day}.json"

        def fetch(d=utc_day):
            rows = []
            for page in client.iter_pages(d, d, allow_total_change=True):
                for raw in page["response"].get("results") or []:
                    try:
                        ts = dt.datetime.fromisoformat(
                            str(raw["timestamp"]).strip().replace("Z", "+00:00"))
                    except (KeyError, ValueError):
                        continue
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=dt.timezone.utc)
                    local = ts.astimezone(BKK)
                    cats = []
                    for key in ("type", "problem_type_abdul"):
                        v = raw.get(key) or []
                        cats.extend([v] if isinstance(v, str) else v)
                    district, sub = traffy_area(raw)
                    decision = classify_flood(raw.get("description"), cats)["flood_classification"]
                    # Store only counts-level fields; no description or reporter data.
                    rows.append([local.date().isoformat(), local.hour, district, sub, decision])
            return rows

        for d_str, hour, district, sub, decision in cached(path, fetch):
            d = dt.date.fromisoformat(d_str)
            if not first <= d <= last:
                continue
            counts[district] += 1
            if decision == "flood":
                flood[district] += 1
                flood_sub[(district, sub)] += 1
                flood_times[district].append((d, hour))
        print(f"  traffy utc {utc_day}", file=sys.stderr)
        utc_day += dt.timedelta(days=1)
    return counts, flood, flood_sub, flood_times


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-09-29")
    ap.add_argument("--end", default=str(dt.datetime.now(BKK).date() - dt.timedelta(days=1)))
    ap.add_argument("--cache", default="work/scan")
    ap.add_argument("--skip-traffy", action="store_true")
    args = ap.parse_args()
    start, end = dt.date.fromisoformat(args.start), dt.date.fromisoformat(args.end)
    days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
    cache = Path(args.cache)

    sensors, stats, wet_hours = scan_sensors(days, cache)
    if args.skip_traffy:
        t_all = t_flood = t_sub = collections.Counter()
        t_times = {}
    else:
        t_all, t_flood, t_sub, t_times = scan_traffy(days, cache)

    by_d = collections.defaultdict(lambda: {"sensors": 0, "wet_sensors": 0, "wet_min": 0,
                                            "stuck_days": 0, "longest_min": 0})
    for code, m in sensors.items():
        d = by_d[norm_district(m.get("district"))]
        s = stats.get(code, {})
        d["sensors"] += 1
        d["wet_min"] += s.get("wet_min", 0)
        d["wet_sensors"] += s.get("wet_min", 0) > 0
        d["stuck_days"] += s.get("stuck_days", 0)
        d["longest_min"] = max(d["longest_min"], s.get("longest_min", 0))

    def overlap(district):
        hours = wet_hours.get(district, set())
        hit = 0
        for day, hour in t_times.get(district, []):
            near = {(day, h) for h in range(hour - 1, hour + 2)}
            hit += bool(hours & near)
        return hit

    rows = []
    for name, d in by_d.items():
        rows.append({"district": name, **d, "wet_hours": round(d["wet_min"] / 60, 1),
                     "traffy_all": t_all.get(name, 0), "traffy_flood": t_flood.get(name, 0),
                     "traffy_flood_near_wet": overlap(name)})
    rows.sort(key=lambda r: (-r["wet_min"], -r["traffy_flood"]))

    print(f"\nwindow {start} .. {end} ({len(days)} days)")
    print(f"{'district':14} {'sens':>4} {'wet':>4} {'wet_h':>6} {'long_h':>6} "
          f"{'stuck':>5} {'tf_all':>6} {'tf_fld':>6} {'near':>5}")
    for r in rows[:15]:
        print(f"{r['district']:14} {r['sensors']:4} {r['wet_sensors']:4} {r['wet_hours']:6} "
              f"{r['longest_min'] / 60:6.1f} {r['stuck_days']:5} {r['traffy_all']:6} "
              f"{r['traffy_flood']:6} {r['traffy_flood_near_wet']:5}")

    print("\ntop sensors")
    top = sorted(stats.items(), key=lambda kv: -kv[1]["wet_min"])[:15]
    for code, s in top:
        m = sensors.get(code, {})
        print(f"{code:12} {norm_district(m.get('district')):12} {s['wet_min'] / 60:6.1f} h "
              f"max {s['max_cm']:>4} cm  ep {s['episodes']:3}  long {s['longest_min'] / 60:4.1f} h "
              f"stuck {s['stuck_days']:2}  {m.get('name', '')}")

    print("\ntop Traffy flood subdistricts")
    for (district, sub), n in t_sub.most_common(15):
        print(f"{district:12} {sub:16} {n}")

    out = cache / "summary"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "districts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(out / "sensors.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code", "district", "name", "lat", "lng", "wet_hours", "max_cm",
                    "episodes", "longest_h", "stuck_days", "null_share", "level_now", "msg_fail"])
        for code, m in sensors.items():
            s = stats.get(code, {})
            slots = s.get("slots") or 1
            w.writerow([code, norm_district(m.get("district")), m.get("name"), m.get("lat"),
                        m.get("lng"), round(s.get("wet_min", 0) / 60, 1), s.get("max_cm", 0),
                        s.get("episodes", 0), round(s.get("longest_min", 0) / 60, 1),
                        s.get("stuck_days", 0), round(s.get("null_slots", 0) / slots, 3),
                        m.get("level"), m.get("msg_fail") or ""])
    print(f"\nwrote {out}/districts.csv and {out}/sensors.csv")


if __name__ == "__main__":
    main()
