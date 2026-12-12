"""Build data/distances.csv: road km between every pair of mandis in data/markets.csv.

One-time build script. One OSRM `table` request over OpenStreetMap roads (public demo router).
A pair OSRM cannot route falls back to straight-line km x 1.3, marked source=approximate.
Every pair (not only from Lasalgaon), so any mandi can be the origin. Standard library only."""
import csv, json, math, pathlib, urllib.request

def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))

def main():
    data = pathlib.Path(__file__).resolve().parent.parent / "data"
    pts = {}
    with open(data / "markets.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["lat"]:  # only mandis with coordinates (the districts around Nashik)
                pts.setdefault(r["mandi"], (float(r["lat"]), float(r["lon"])))
    names = sorted(pts)
    coords = ";".join(f"{pts[n][1]},{pts[n][0]}" for n in names)
    url = f"https://router.project-osrm.org/table/v1/driving/{coords}?annotations=distance"
    req = urllib.request.Request(url, headers={"User-Agent": "mandi-desk-build/1.0 (one-time distance table)"})
    with urllib.request.urlopen(req, timeout=120) as r:
        res = json.load(r)
    if res.get("code") != "Ok":
        raise SystemExit(f"OSRM: {res.get('code')} {res.get('message')}")
    out = []
    for i, a in enumerate(names):
        for j, b in enumerate(names):
            m = res["distances"][i][j]
            if m is None:
                out.append({"from_mandi": a, "to_mandi": b, "road_km": round(km(pts[a], pts[b]) * 1.3, 1), "source": "approximate"})
            else:
                out.append({"from_mandi": a, "to_mandi": b, "road_km": round(m / 1000, 1), "source": "osrm"})
    with open(data / "distances.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["from_mandi", "to_mandi", "road_km", "source"], lineterminator="\n")
        w.writeheader(); w.writerows(out)
    print(f"wrote {len(out)} pairs for {len(names)} mandis; approximate: {sum(r['source'] == 'approximate' for r in out)}")

if __name__ == "__main__":
    main()
