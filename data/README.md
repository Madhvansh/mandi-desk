# Data

Four committed files, all built once by the scripts in `scripts/`. The app never calls an outside service.

| File | What it is | Rows |
| --- | --- | --- |
| `prices.csv` | Daily wholesale prices for Onion, Tomato and Potato at every Maharashtra mandi that reported, 1 Jun to 11 Dec 2026, exactly as published | 26,354 |
| `markets.csv` | Every market name in `prices.csv` mapped to one mandi, with coordinates for the 73 mandis in the districts around Nashik | 212 names, 114 mandis |
| `distances.csv` | Road km between every pair of those 73 mandis, so any of them can be the origin | 5,329 |
| `aliases.csv` | Other names people use: kanda, pyaz, कांदा, Sinnar for Sinner, Vinchur for Lasalgaon(Vinchur) | 85 |

## prices.csv

- **Source.** data.gov.in resource "Variety-wise Daily Market Prices Data of Commodity" (id `35985678-0d79-46b4-9ed6-6f13308a1d24`), published from Agmarknet by the Directorate of Marketing and Inspection, Ministry of Agriculture and Farmers Welfare. Licence: Government Open Data License, India (GODL-India), which allows reuse with attribution.
- **Retrieved** 13 Dec 2026, about 02:40 IST, with:
  `DATA_GOV_IN_KEY=... python scripts/fetch_prices.py --from 2026-06-01 --to 2026-12-12`
  The run asked for 12 Dec too, and got 0 rows for it: 12 Dec had not been published yet. The run makes one request per day and commodity. A personal key (free, from data.gov.in, My Account) is needed: the public sample key returns 10 rows per request.
- **Contents.** Columns are `state, district, market, commodity, variety, grade, arrival_date, min_price, max_price, modal_price`. Prices are ₹ per quintal (100 kg). `arrival_date` is the date of the report, not a quantity. Onion has 13,134 rows, Tomato 7,953 and Potato 5,267. Every calendar day from 1 Jun to 11 Dec has rows; 12 Dec had none yet.
- **Changes from the source.** Dates are written as YYYY-MM-DD, and spaces around text values are trimmed. No row was dropped, added or edited. Row identity is the line number in this file: the header is line 1.
- **Paise in the modal price.** 183 onion rows carry paise in the modal price, all from two private yards: Dhule (Pratap Nana Mahale) 93 and Deola (Shri Rameshwar) 90. They are used as published.
- **What is not in it.** Arrival quantities: Agmarknet publishes them in a separate report, and this resource does not carry them. Also missing: retail prices, payment terms, weather and forecasts.

### What we measured in it, and what the app does about each

1. **Every market was renamed in August.** "Lasalgaon APMC" became "APMC Lasalgaon". Chandwad appears under three names.
   - From 1 Aug to 2 Sep most markets were published under both names.
   - Grouped by raw name, one mandi would look like two, each reporting half the days, and August would count twice.
   - `markets.csv` maps every name to one mandi.
2. **Rows identical apart from the name count once.** This removes 3,731 rows (26,354 become 22,623): 3,228 in August, 384 in September, 57 in June and 62 in October.
   - The June ones come from two older pairs of names for the same yard, such as "Pimpalgaon APMC" and "Pimpalgaon Baswant APMC".
   - 242 of the 3,731 are the same row repeated under the same name.
   - Where the two names disagree on a day, both rows are kept and the day's median uses them.
3. **Some mandis publish more than one row for the same day, variety and grade, with different prices.** This happens 231 times over the period (370 times counting rows that differ only in the min or max price), for example two auction lots. That day's price is the median of the rows' modal prices, and the receipt lists every line used.
4. **The same onion goes by different labels.**
   - In Nashik district, onion is "Unhali" (summer onion, harvested in spring and stored) from June to November.
   - At Lasalgaon the new season's red onion appears as "Red" from 22 Oct. A few other Nashik district yards published "Red" rows earlier: 18 rows before 22 Oct, the first at Satana on 15 Jun.
   - Pimpalgaon Baswant's main yard (from 2 Nov) and Nashik (from 1 Dec) label the new crop "Pole". Neither publishes a single "Red" row in the whole period.
   - One yard used both labels: Chandanpuri (Malharshree, private) has 8 onion rows labelled "Red" and 2 labelled "Pole".
   - Field sources describe Pol as a kharif-season red onion. They differ on whether it is the main or the late kharif crop.
   - The same market committee calls it "Pole" at its main yard and "Red" at its Saykheda sub-yard.
   - **Decision (Madhvansh):** `plan_trucks` counts "Pole" as "Red" and says so in its assumptions. The reason is the label evidence above. The effect is that red onion plans include Pimpalgaon Baswant (29 km from Lasalgaon) and Nashik. `strict_variety` turns this off, and `get_prices` always shows the label as published.
5. **Mandis do not report every day.** Most do not report on Sundays.
   - Around Diwali (8 Nov), Nashik district fell from 15 to 19 onion mandis reporting a day to 0 to 3, from 6 to 12 Nov. It had 8 and 6 on 13 and 14 Nov, and was back to normal on 16 Nov.
   - A missing report is a gap in the data, not proof that a yard was shut. Lasalgaon(Vinchur) reported on 10 Nov (line 22512).
   - On 11 Dec, the 29 mandis within 150 road km of Lasalgaon that sold "Red" onion reported on these numbers of days in the last 7:

     | Days in the last 7 | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |
     | --- | --- | --- | --- | --- | --- | --- | --- | --- |
     | Mandis | 1 | 5 | 8 | 5 | 5 | 1 | 3 | 1 |

   - Over September to December, among red onion mandis within 150 road km of Lasalgaon that were active in the previous 30 days, 43% reported on 4 or more of 7 days and 62% on 3 or more.
   - **Decision (Madhvansh):** `min_reporting_days` defaults to 4. This keeps the regular reporters (19 of the 29 on 11 Dec, before adding "Pole") and leaves out the yards that report 3 days a week or less. The answer lists every left-out mandi with its count.
6. **Lasalgaon itself is well covered.** It reported onion on 149 of the 154 days on which at least five Nashik district mandis reported.

## markets.csv

Columns: `mandi, market, district, town, lat, lon, coord_source`.

- **One mandi per market committee yard.** The name is cleaned the same way for every row: drop "APMC" and the long Marathi committee prefix, and give private markets a short name.
- **Sub-yards are their own mandis**, because they are separate auctions in separate towns: Lasalgaon(Vinchur) is 4.7 km from Lasalgaon and Lasalgaon(Niphad) is 19.5 km.
- **Coordinates come from OpenStreetMap Nominatim**, at one request a second. They exist only for the 11 districts around Nashik, which is the planner's reach; the other mandis keep their mapping but no coordinates.
  - A sub-yard is placed by the town in its brackets, never by the parent name, which would put it 0 km from the main yard.
  - The point is the town's place node (64 mandis) or a landmark inside the town such as the railway station (8).
  - Chandanpuri is placed at nearby Malegaon (1, marked approximate).
  - A match more than 150 km from its own district's headquarters is rejected as a same-name village elsewhere. The guard caught Lasur and Manjri. Saykheda had first landed 318 km away, which is why the guard exists.
  - Spellings that differ from OpenStreetMap's are listed in `scripts/build_markets.py`: Sinner is Sinnar, Chandwad is Chandvad, Saykheda is Saikheda, and Mumbai's markets are at Vashi.
- Rebuild with `python scripts/build_markets.py`.

## distances.csv

Columns: `from_mandi, to_mandi, road_km, source`.

- One-way driving distance over OpenStreetMap roads, from one OSRM `table` request to the public router, for all 73 × 73 pairs.
- `source` is `osrm` for every pair. A pair OSRM cannot route would be straight-line km × 1.3, marked `approximate`; there are none.
- The two directions can differ, by up to 44 km (Chandwad to Pune 281.0 km, back 237.2 km), because of one-way roads and different routes. 169 of the 2,628 pairs differ by more than 10 km. The planner uses the distance from the origin to each mandi.
- Rebuild with `python scripts/build_distances.py`.

## aliases.csv

Columns: `alias, canonical, kind`, where `kind` is commodity, variety or market. These are the names a manager types or says: kanda, pyaz, batata; lal kanda for Red; Sinnar, Kalwan, Deola; the Marathi and Hindi spellings of the main mandis.

## Licences and attribution

- `prices.csv`: data.gov.in, Government Open Data License – India (GODL-India, https://data.gov.in/government-open-data-license-india). Source: Agmarknet, Directorate of Marketing and Inspection, Government of India.
- Coordinates in `markets.csv`, and `distances.csv`: © OpenStreetMap contributors, available under the Open Database License (ODbL) 1.0 (https://opendatacommons.org/licenses/odbl/1-0/). Distances were computed with OSRM (http://project-osrm.org/) on OpenStreetMap data; `distances.csv` is a derived database under the same licence.
