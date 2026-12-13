"""Build data/markets.csv: every raw market name in data/prices.csv mapped to one mandi, with coordinates near Nashik.

Why the mapping exists (measured on the fetched data, 13 Dec 2026): Agmarknet renamed every market
in August 2026 ("Lasalgaon APMC" -> "APMC Lasalgaon"; Chandwad appears under three names) and
published both names from 1 Aug to 2 Sep (2,547 identical row pairs of the "APMC X" / "X APMC" kind; in all,
3,731 rows identical apart from the name collapse, see data/README.md). Grouping by the raw name would
split one mandi into two that each report half the days, and double-count August.
Sub-yards are separate auctions in separate towns and stay separate mandis; they are geocoded by the
town in brackets ("Lasalgaon(Niphad)" -> Niphad), never by the parent name.
Coordinates (only for the districts around Nashik, the planner's reach): OpenStreetMap Nominatim, one
request a second (its usage policy), the town's place node, never a taluka boundary.
Writes markets.csv: mandi, market, district, town, lat, lon, coord_source. Review the printed table
by hand before committing. Standard library only; one-time build script (needs internet)."""
import argparse, csv, json, math, pathlib, re, sys, time, urllib.parse, urllib.request

# raw-name stem (after removing the APMC prefix/suffix) -> mandi display name; private markets get short names
MANDI_FIX = {
    "CHANDWAD": "Chandwad", "Chandvad": "Chandwad", "Pimpalgaon": "Pimpalgaon Baswant", "Nasik": "Nashik",
    "Malharshree Khajgi Krushi Utpann Bajar, Chandanpuri Tal Malegaon, Nashik": "Chandanpuri (Malharshree, private)",
    "Shivsiddha Govind Producer Company Ltd Sanchalit Khajgi Krush Utpann Bajar, Samati-Nashik": "Nashik (Shivsiddha Govind FPC, private)",
    "Shivsiddha Govind Producer Company Ltd Sanchalit Khajgi Krushi Utpann Bajar Samati-Abhona-Kalwan": "Abhona (Shivsiddha Govind FPC, private)",
    "Shri Rameshwar Krushi Market, M.Nagar, Tal Deola, Dist Nashik": "Deola (Shri Rameshwar, private)",
    "Omchatinya Multi State Agro Purpose Co-Op Society, Dist Ahilyanagar": "Ahilyanagar (Omchatinya, private)",
    "Prasanna Krushi Market, Tal Parnet, Dist Ahilyanagar": "Parner (Prasanna, private)",
    "Shree Sairaj Krushi Market, Dist Ahilyanagar": "Ahilyanagar (Sairaj, private)",
    "Janata Agri Market (DLS Agro Infrastructure Pvt Ltd), Dist Dhule": "Dhule (Janata, private)",
    "Pratap Nana Mahale Khajgi Krushi Uttpana Bazar, Samati-Dhule": "Dhule (Pratap Nana Mahale, private)",
    "Premium Krushi Utpanna Bazar, Nashik": "Nashik (Premium, private)",
}
DISTRICT_FIX = {"Chattrapati Sambhajinagar": "Chhatrapati Sambhajinagar"}
# town to geocode, when Agmarknet's spelling differs from OpenStreetMap's
TOWN_FIX = {"Sinner": "Sinnar", "Kalvan": "Kalwan", "Devala": "Deola", "Vaijpur": "Vaijapur", "Jalana": "Jalna",
            "Khadiki": "Khadki", "Chattrapati Sambhajinagar": "Chhatrapati Sambhajinagar", "Nashik": "Nashik",
            "Chandwad": "Chandvad", "Saykheda": "Saikheda", "Lasur Station": "Lasur", "Newasa": "Nevasa", "Mumbai": "Vashi", "Mumbai-Onion & Potato Market": "Vashi", "Alephata": "Ale"}  # Mumbai APMC markets are at Vashi
# when OpenStreetMap has no place for a town, the nearest town that it has (marked approximate in coord_source)
NEAREST = {"Chandanpuri": "Malegaon"}

def mandi_of(market):
    s = re.sub(r"(?i)^AGRICULTURE PRODUCE MARKET COMITEE\s+", "", market.strip())
    s = re.sub(r"^APMC\s+", "", s); s = re.sub(r"\s+APMC$", "", s)
    return MANDI_FIX.get(s, s)

def town_of(mandi):
    m = re.match(r"^([^()]+)\(([^),]+)\)$", mandi)  # "Lasalgaon(Niphad)" -> Niphad
    t = m.group(2) if m and "private" not in mandi else re.sub(r"\s*\(.*\)$", "", mandi)
    return TOWN_FIX.get(t.strip(), t.strip())

CACHE = {}  # query -> raw Nominatim results, so a change to the choice rule needs no new requests
TOWNLIKE = {"city", "town", "village", "hamlet", "suburb", "quarter", "neighbourhood", "locality", "isolated_dwelling"}

TIERS = (("place", lambda x: x["category"] == "place" and x["type"] in TOWNLIKE),
         ("landmark in town", lambda x: x["category"] not in ("boundary", "highway", "waterway", "natural", "mountain_pass", "place")),
         ("taluka centroid, approximate", lambda x: x["category"] == "boundary"))

def search(q, ua):
    if q not in CACHE:
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({"q": q, "format": "jsonv2", "limit": 10, "countrycodes": "in"})
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua}), timeout=30) as r:
            CACHE[q] = [{k: x.get(k) for k in ("category", "type", "lat", "lon", "display_name")} for x in json.load(r)]
        time.sleep(1.1)
    return CACHE[q]

def geocode(queries, ua, near=None, max_km=150):
    """Best town-level point over all queries: a place node first, else a landmark inside the town
    (station, hospital), and a taluka boundary centroid only as the last resort (it can be ~6 km off).
    With near (the district HQ), skips namesakes more than max_km away ("Lasur", "Manjri" exist elsewhere too)."""
    for tier, ok in TIERS:
        for q in queries:
            hit = next((x for x in search(q, ua) if ok(x) and (near is None or km(near, (float(x["lat"]), float(x["lon"]))) <= max_km)), None)
            if hit:
                return float(hit["lat"]), float(hit["lon"]), f"{tier} ({hit['category']}/{hit['type']}): {hit['display_name']}"
    return None

def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))

def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(pathlib.Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--districts", default="Nashik,Ahilyanagar,Chattrapati Sambhajinagar,Dhule,Jalgaon,Pune,Thane,Palghar,Mumbai,Jalna,Buldhana")
    ap.add_argument("--user-agent", default="mandi-desk-build/1.0 (one-time geocoding for a take-home project)")
    a = ap.parse_args()
    data = pathlib.Path(a.data); want = {d.strip() for d in a.districts.split(",")}
    seen = {}
    with open(data / "prices.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            k = (r["market"], r["district"]); seen[k] = seen.get(k, 0) + 1
    cache_file = data / "raw" / "geocode_cache.json"  # build-time only, not committed
    if cache_file.exists():
        CACHE.update(json.loads(cache_file.read_text(encoding="utf-8")))
    missing = []
    origin = geocode(["Lasalgaon, Nashik, Maharashtra, India"], a.user_agent)
    hq = {}
    cache, rows = {}, []
    for (market, district), n in sorted(seen.items()):
        mandi = mandi_of(market); town = town_of(mandi)
        row = {"mandi": mandi, "market": market, "district": district, "town": "", "lat": "", "lon": "",
               "coord_source": "not geocoded: outside the districts around Nashik", "_km": 9999, "_n": n}
        if district in want:
            dist = DISTRICT_FIX.get(district, district)
            if (town, dist) not in cache:  # district first: Maharashtra has many villages called Vani
                if dist not in hq:
                    hq[dist] = geocode([f"{dist}, Maharashtra, India"], a.user_agent)[:2]
                g = geocode([f"{town}, {dist}, Maharashtra, India", f"{town}, Maharashtra, India"], a.user_agent, near=hq[dist])
                src = "OpenStreetMap Nominatim, "
                if not g and town in NEAREST:
                    g = geocode([f"{NEAREST[town]}, {dist}, Maharashtra, India"], a.user_agent, near=hq[dist]); src = f"approximate, nearest town {NEAREST[town]}: "
                cache[(town, dist)] = (g, src)
            g, src = cache[(town, dist)]
            if not g:
                missing.append(f"{market!r} -> {town!r}"); continue
            row.update(town=town, lat=round(g[0], 5), lon=round(g[1], 5), coord_source=src + g[2][:110], _km=km(origin[:2], g[:2]))
        rows.append(row)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(CACHE, ensure_ascii=False, indent=0), encoding="utf-8")
    if missing:
        sys.exit("NOT FOUND (add to TOWN_FIX or NEAREST), markets.csv not written:\n  " + "\n  ".join(sorted(set(missing))))
    rows.sort(key=lambda r: (r["_km"], r["mandi"], r["market"]))
    for r in rows:
        if r["_km"] == 9999: continue
        print(f"{r['_km']:6.1f} km | {r['mandi']:<38} | {r['market']:<45.45} | {r['town']:<26} | {r['_n']} rows")
    with open(data / "markets.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["mandi", "market", "district", "town", "lat", "lon", "coord_source"], extrasaction="ignore", lineterminator="\n")
        w.writeheader(); w.writerows(rows)
    geo = [r for r in rows if r["lat"] != ""]
    print(f"wrote {len(rows)} raw names -> {len({r['mandi'] for r in rows})} mandis; geocoded {len({r['mandi'] for r in geo})} mandis in the districts around Nashik")

if __name__ == "__main__":
    main()
