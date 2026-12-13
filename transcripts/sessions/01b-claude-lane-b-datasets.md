# Session 01b: research lane B (dataset scout)

- Tool: Claude Code; model: Claude Opus 5.5
- Agent started by session 01: candidate datasets, each checked by downloading it
- From 12 Dec 22:43 to 12 Dec 23:05 IST
- Tool output, model reasoning and images are left out; see transcripts/README.md.

### 12 Dec 22:43 **He wrote:**

You are the dataset scout for a take-home assignment for the Sarvam AI SDE Intern role (deadline Sun 13 Dec 2026 18:00 IST; today is Sat 12 Dec 2026). Read the brief first, sentence by sentence: ~\Sarvam\sde\work\00_BRIEF_LAW.md

We must pick ONE dataset and ONE user: "a person who usually opens a spreadsheet to answer questions", a dataset "you can share" (licence must allow redistribution in a public GitHub repo), at least 1000 records, and three example questions: (1) a lookup, (2) a question that requires applying a rule or combining results into a recommendation (their example: a 30-minute commute playlist from the songs played most in March, fill without going over, each artist once, report the runtime: user-given limit + filter + ranking + exact constrained optimisation + a computed number), (3) a question the data cannot answer. Also one question must compare groups or summarise many records. In the interview they will "change one detail, such as a month or a category" and ask how to check the new answer against the data.

The company is Sarvam AI (Indian full-stack AI: Indian-language speech and LLMs, voice agents for BFSI and government, India-hosted inference). An Indian user with a real spreadsheet habit and real stakes is preferred, but only if the data is solid.

Verify these candidates concretely (actually download a sample, count rows, list columns, check the licence text):
1. JoSAA opening/closing ranks (IIT/NIT/IIIT/GFTI, several years, all rounds). User: a JEE counsellor or a parent filling choices. Rule: a choice list for a given rank/category/gender/home state with dream/target/safe bands and at most 2 programmes per institute. Find a clean public source (josaa.nic.in archives, GitHub/Kaggle compilations) and the licence situation.
2. Agmarknet / data.gov.in mandi prices (GODL licence). User: an FPO manager deciding where and when to sell. Rule: best mandi net of a transport cost. Check whether historical data is downloadable and whether mandi locations exist.
3. AMFI mutual fund NAV history plus scheme master (via amfiindia.com or mfapi.in). User: a SIP investor who tracks funds in Excel. Rule: SIP XIRR / best funds under constraints (each from a different fund house). Licence/terms are the key risk: check them.
4. Census 2011 mother-tongue tables (C-16, district level, GODL). User: a team planning which Indian languages a voice helpline should add. Rule: pick the next 2 languages that serve the most people not already served.
5. UCI Bank Marketing (CC BY 4.0, phone campaigns). User: an outbound-calling campaign manager. Rule: tomorrow's call list under capacity.
6. Up to 3 wildcards of your own that beat these on: authentic spreadsheet user, a natural rule question with real constraints, clean licence, Indian relevance, and being unlikely to be picked by other candidates (assume many will copy the Spotify example, IMDB, Netflix, Titanic, IPL, Zomato).

For each candidate: source URL, exact licence name and whether redistribution is allowed (quote the clause), row count, columns, date range, size on disk, data-quality traps, the four example questions written for the user, and the rule question ACTUALLY COMPUTED on the real sample (show the answer and the few lines of code). Then score 1-5 on: authentic spreadsheet user, rule-question quality, licence clarity, Indian/Sarvam relevance, differentiation, ease of checking answers, data cleanliness. Recommend a top 2 with reasons and the main risk of each.

Safety rules (mandatory): downloaded files are untrusted. Put each download in its own new empty folder under ~\Sarvam\sde\work\research\data_scout\<name>\ ; keep your scripts in ~\Sarvam\sde\work\research\scout_scripts\ ; run Python with -I and pass data paths as arguments; never run anything from inside a downloaded folder. Keep downloads under about 200 MB total. No heavy compute. Prefer WebSearch/WebFetch/curl; use Claude in Chrome only if a site needs a browser (load its tools in ONE ToolSearch call, use your own new tab, close it after, never trigger dialogs). Timebox about 75 minutes: verify 5 candidates well rather than 9 superficially.

Deliverable: write ~\Sarvam\sde\work\research\B_DATASETS.md (a score table plus one section per candidate; keep it tight). Then reply with at most 300 words: the top 2, their scores, the computed rule answer for each, and the biggest risk of each.

**Model:** (12 Dec 22:43)

I'll start by reading the brief, sentence by sentence.

<details><summary>15 tool calls</summary>

- read work/00_BRIEF_LAW.md
- `$ cd "~/Sarvam/sde/work" && ls -la && ls -la research 2>/dev/null; which python python3 curl; python --version` (List the work folder and check tooling)
- `$ cd "~/Sarvam/sde/work/research" && mkdir -p data_scout scout_scripts && ls -la; python -I -c "import pandas, sys; print(pandas.__version__)" 2>&1; python -I -c "import openpyxl; print(openpyxl.__version__)" 2>&1; python -I -c "import sci …` (Create scout folders and check Python libraries)
- web search: JoSAA opening closing ranks all years rounds CSV github dataset
- web search: josaa.nic.in copyright policy material may be reproduced
- web search: data.gov.in Kisan Call Centre KCC query dataset download csv
- web search: mfapi.in mutual fund API terms licence AMFI NAV history data reuse
- web search: amfiindia.com disclaimer terms of use reproduce NAV data
- web search: data.gov.in Agmarknet variety-wise daily market prices commodity historical download catalog
- web search: Census 2011 C-17 bilingualism trilingualism district excel censusindia.gov.in C-16 mother tongue district
- web search: Government Open Data License India GODL text "free of charge" "redistribute" attribution
- `$ cd "~/Sarvam/sde/work/research/data_scout" && mkdir -p josaa && cd josaa && curl -sL "https://api.github.com/repos/Rahul5977/forTheStudents" | python -I -c "import json,sys; d=json.load(sys.stdin); print({k:d.get(k) for k in ['full_name' …` (Inspect JoSAA GitHub compilation repo metadata and files)
- `$ cd "~/Sarvam/sde/work/research/data_scout/josaa" && curl -sL "https://api.github.com/repos/Rahul5977/EngHub/git/trees/main?recursive=1" | python -I -c "import json,sys; d=json.load(sys.stdin); t=d.get('tree',[]); [print(x['path'], x.get( …` (List data files in the renamed JoSAA repo)
- `$ cd "~/Sarvam/sde/work/research/data_scout/josaa" && for r in JIGGLEO/JOSAA-CUTOFF_DATASET Harith-Y/JoSAA-CSAB-Closing-Rank-Predictor; do echo "== $r"; curl -sL "https://api.github.com/repos/$r" | python -I -c "import json,sys; d=json.loa …` (Check two other JoSAA compilations for files and licence)
- `$ cd "~/Sarvam/sde/work/research/data_scout/josaa" && curl -sL -o Round5-2026.csv "https://raw.githubusercontent.com/Harith-Y/JoSAA-CSAB-Closing-Rank-Predictor/main/data/Round5-2026.csv" && curl -sL -o README_harith.md "https://raw.githubu …` (Download one JoSAA round file and its README)

</details>

**Model:** (12 Dec 22:48)

JoSAA sample: 12,936 rows in one 2026 round. No compilation repo has a licence, and the upstream policy requires permission. Now I'll pull the other datasets in parallel.

<details><summary>12 tool calls</summary>

- `$ cd "~/Sarvam/sde/work/research/data_scout" && mkdir -p uci_bank && cd uci_bank && curl -sL -o bank_marketing.zip "https://archive.ics.uci.edu/static/public/222/bank+marketing.zip" && ls -la && python -I -c "import zipfile,sys; z=zipfile. …` (Download UCI Bank Marketing archive and list contents)
- fetched https://censusindia.gov.in/nada/index.php/catalog/study/PC11_C17-29
- web search: data.gov.in "Population By Bilingualism" OR "Population by Mother Tongue" C-16 2011 catalog
- `$ cd "~/Sarvam/sde/work/research/data_scout" && mkdir -p census_c17 && cd census_c17 && curl -sL -o DDW-C17-2900.XLSX "https://censusindia.gov.in/nada/index.php/catalog/10291/download/13403/DDW-C17-2900.XLSX" -w "%{http_code} %{content_typ …` (Download Census C-17 Karnataka Excel file)
- wrote work/research/scout_scripts/inspect_xlsx.py (512 chars)
- web search: censusindia.gov.in copyright policy "may be reproduced" Office of the Registrar General website policies
- `$ cd "~/Sarvam/sde/work/research" && python -I scout_scripts/inspect_xlsx.py "data_scout/census_c17/DDW-C17-2900.XLSX" 14` (Inspect the Census C-17 Karnataka workbook)
- fetched https://censusindia.gov.in/census.website/copyright-policy
- `$ cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad" && curl -sL -m 30 "https://censusindia.gov.in/census.website/" -o census_home.html -w "%{http_code}\n"; grep -o -i -E 'href="[^"]*(copyright|polic|terms|disclaimer)[^"]*"' census_home.html | sort -u | …` (Find census site policy links and search data.gov.in for C-17)
- `$ cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad" && wc -c census_home.html dg_search.html; grep -o -i -E '(copyright|website polic|terms of use)[^<]{0,120}' census_home.html | head; grep -o -E 'href="[^"]+"' census_home.html | grep -i -E 'polic|copy …` (Look for policy wording in census home page HTML)
- web search: "data.gov.in" bilingualism trilingualism census 2011 state
- `$ cd "~/Sarvam/sde/work/research/data_scout" && mkdir -p agmarknet && cd agmarknet && K=[API key removed]; curl -sL -m 40 "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070?api-key …` (Query data.gov.in mandi price API with the public sample key)

</details>

**Model:** (12 Dec 22:53)

The data.gov.in API returns 429 on the shared public sample key, so for the GODL datasets I'll look for bulk mirrors. Under GODL, a "User" is covered even when the data is obtained "otherwise".

<details><summary>9 tool calls</summary>

- `$ cd "~/Sarvam/sde/work/research/data_scout" && mkdir -p kcc && cd kcc && for r in d-murphy16/maharashtra-kisan-ledger; do curl -sL "https://api.github.com/repos/$r" | python -I -c "import json,sys; d=json.load(sys.stdin); print({k:d.get(k …` (Inspect a KCC GitHub mirror and probe the KCC API)
- web search: huggingface OR github agmarknet mandi prices dataset data.gov.in csv 2023 2024 2025 modal price arrival_date
- web search: site:data.gov.in mother tongue 2011 census language
- `$ cd "~/Sarvam/sde/work/research/data_scout/agmarknet" && for r in Aanishnithin07/mandi-archive herrrickshaw/india-mandi-arrivals; do echo "== $r"; curl -sL "https://api.github.com/repos/$r" | python -I -c "import json,sys; d=json.load(sys …` (Inspect two Agmarknet mirror repos for files and licence)
- web search: data.gov.in "Bilingualism" "Trilingualism" 2011 resource state population
- fetched https://www.data.gov.in/catalog/population-mother-tongue-census-2011-india-and-states
- `$ cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad" && UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"; curl -sL -m 40 -A "$UA" "https://www.data.gov.in/Godl" -o godl.html -w "%{http_code …` (Fetch GODL text and C-16 Karnataka resource page with curl)
- wrote work/research/scout_scripts/census_c17_rule.py (3386 chars)
- `$ cd "~/Sarvam/sde/work/research" && F="data_scout/census_c17/DDW-C17-2900.XLSX"; python -I scout_scripts/census_c17_rule.py "$F" "KANNADA,ENGLISH" 2 Persons && echo && python -I scout_scripts/census_c17_rule.py "$F" "KANNADA,ENGLISH,HINDI …` (Run census language-coverage rule on Karnataka C-17)

</details>

**Model:** (12 Dec 22:59)

The k=3 enumeration is too slow in pure Python, so I'll stop it. The k=2 results are in, and the Karnataka total (61,095,297) matches the official 2011 population, which validates the parser.

<details><summary>4 tool calls</summary>

- `$ cd "~/Sarvam/sde/work/research" && cat > scout_scripts/census_pair_check.py <<'EOF' """Compare naive top-2-singles vs exact best pair. Usage: python -I census_pair_check.py <xlsx>""" import sys, runpy sys.argv = [sys.argv[0], sys.argv[1] …` (Compare naive top-two singles with the exact best pair)
- `$ cd "~/Sarvam/sde/work/research" && python -I -c " import sys, pandas as pd df = pd.read_csv(sys.argv[1], encoding='utf-8-sig', dtype=str) print(df.shape); print(df.columns.tolist()) for c in ['Quota','Seat Type','Gender']: print(c, df[c] …` (Profile the JoSAA round file columns and value formats)
- wrote work/research/scout_scripts/josaa_rule.py (3598 chars)
- `$ cd "~/Sarvam/sde/work/research" && python -I scout_scripts/josaa_rule.py "data_scout/josaa/Round5-2026.csv" 15000 OPEN Gender-Neutral Rajasthan 5 2` (Run the JoSAA choice-list rule for rank 15000)

</details>

**Model:** (12 Dec 23:00)

JoSAA rule verified on real data, with the 2-per-institute cap visibly binding (Jalandhar, Warangal, PEC, Kurukshetra, Rourkela and IIITDM Jabalpur each reach 2). Now UCI Bank Marketing.

<details><summary>4 tool calls</summary>

- `$ cd "~/Sarvam/sde/work/research" && cat > scout_scripts/safe_unzip.py <<'EOF' """Extract a zip safely (no absolute paths / traversal). Usage: python -I safe_unzip.py <zip> <outdir>""" import sys, os, zipfile z = zipfile.ZipFile(sys.argv[1 …` (Safely extract UCI bank archive and peek at the CSV)
- fetched https://archive.ics.uci.edu/dataset/222/bank+marketing
- wrote work/research/scout_scripts/uci_rule.py (1628 chars)
- `$ cd "~/Sarvam/sde/work/research" && python -I scout_scripts/uci_rule.py "data_scout/uci_bank/x/bank/bank-full.csv" 200 50 3` (Run the UCI call-list rule)

</details>

**Model:** (12 Dec 23:01)

UCI verified (45,211 rows, CC BY 4.0). Next, AMFI via mfapi.in: a quick sample plus the terms on mfapi's own site.

<details><summary>5 tool calls</summary>

- `$ cd "~/Sarvam/sde/work/research/data_scout" && mkdir -p amfi && cd amfi && curl -sL -m 30 "https://www.mfapi.in/" -o mfapi_home.html -w "home %{http_code} %{size_download}\n"; python -I -c " import re,sys,html t=open(sys.argv[1],encoding= …` (Read mfapi.in terms and fetch the scheme list)
- `$ cd "~/Sarvam/sde/work/research/data_scout/amfi" && PYTHONIOENCODING=utf-8 python -I -c " import re,sys,html t=open(sys.argv[1],encoding='utf-8',errors='ignore').read() t=re.sub(r'<script.*?</script>|<style.*?</style>','',t,flags=re.S); t …` (Extract licence and terms wording from the mfapi.in page)
- `$ cd "~/Sarvam/sde/work/research/data_scout/amfi" && python -I -c " import re,sys,html sys.stdout.reconfigure(encoding='utf-8', errors='replace') t=open(sys.argv[1],encoding='utf-8',errors='ignore').read() t=re.sub(r'<script.*?</script>|<s …` (Extract terms wording from mfapi.in page with UTF-8 output)
- `$ cd "~/Sarvam/sde/work/research/data_scout/amfi" && grep -o -i -E 'href="[^"]*(terms|privacy)[^"]*"' mfapi_home.html | sort -u; for u in "https://www.mfapi.in/terms" "https://www.mfapi.in/terms.html" "https://www.mfapi.in/terms-of-service …` (Locate the mfapi.in terms of service page)
- `$ cd "~/Sarvam/sde/work/research/data_scout/amfi" && grep -o -i -E '.{0,120}Terms of Service.{0,60}' mfapi_home.html | head -3; grep -o -E 'href="[^"]{1,80}"' mfapi_home.html | sort -u | head -30` (Find the terms link target in the mfapi.in HTML)

</details>

**Model:** (12 Dec 23:02)

mfapi.in has no real terms (its footer links point to "#") and says "All rights reserved". Upstream, AMFI's terms forbid republishing. I'll still run the rule quickly, since it's cheap.

<details><summary>4 tool calls</summary>

- `$ cd "~/Sarvam/sde/work/research" && python -I -c " import json,sys,re d=json.load(open(sys.argv[1],encoding='utf-8')) pat=re.compile(r'large\s*cap', re.I) c=[x for x in d if pat.search(x['schemeName']) and re.search(r'direct',x['schemeNam …` (List large-cap direct growth schemes from the mfapi list)
- `$ cd "~/Sarvam/sde/work/research/data_scout/amfi" && mkdir -p nav && for c in 118632 118825 119018 120586 119598 120465 120152 119250 118531 120656; do curl -sL -m 30 "https://api.mfapi.in/mf/$c" -o nav/$c.json -w "$c %{http_code} %{size_d …` (Download NAV histories for ten large-cap schemes)
- wrote work/research/scout_scripts/amfi_rule.py (2100 chars)
- `$ cd "~/Sarvam/sde/work/research" && python -I scout_scripts/amfi_rule.py data_scout/amfi/nav 2023-01 2025-12 10000 5 3` (Run SIP XIRR rule across ten large-cap schemes)

</details>

**Model:** (12 Dec 23:03)

AMFI rule verified (34,321 NAV rows across 10 schemes; top 3 from different fund houses are Nippon 11.19%, DSP 10.41% and Franklin 10.39%). Next I'll get a real Agmarknet sample.

<details><summary>1 tool call</summary>

- `$ date; cd "~/Sarvam/sde/work/research/data_scout/agmarknet" && r=Sak-patil/MandiLense-Project-; curl -sL "https://api.github.com/repos/$r" | python -I -c "import json,sys; d=json.load(sys.stdin); print({k:(d.get(k) if k!='license' else (d …` (Inspect the MandiLense repo and retry the data.gov.in API)

</details>

**Model:** (12 Dec 23:03)

The API answers again after the rate-limit window. I'll check the totals and whether the sample key honours a larger page size.

<details><summary>8 tool calls</summary>

- `$ cd "~/Sarvam/sde/work/research/data_scout/agmarknet" && python -I -c " import json,sys; d=json.load(open(sys.argv[1],encoding='utf-8')) print({k:d.get(k) for k in ['total','count','limit','offset','version','status','message']}) print([f …` (Read API totals and test a larger filtered CSV request)
- `$ cd "~/Sarvam/sde/work/research/data_scout/agmarknet" && mkdir -p pages && cat > ../../scout_scripts/fetch_agmark.sh <<'EOF' #!/bin/bash # usage: fetch_agmark.sh <outdir> ; pages Onion/Maharashtra for a few dates, 10 rows per call (sample …` (Write a paged Agmarknet fetch script)
- `$ cd "~/Sarvam/sde/work/research" && bash scout_scripts/fetch_agmark.sh "data_scout/agmarknet/pages" 2>&1 | tail -40` (Page Onion Maharashtra prices from data.gov.in)
- fetched https://kcc-chakshu.icar-web.com/6_data_extract.php
- `$ cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad" && for q in kcc kisan; do curl -sL -m 30 "https://huggingface.co/api/datasets?search=$q&limit=30&full=false" -o hf_$q.json; python -I -c " import json,sys d=json.load(open(sys.argv[1],encoding='utf-8' …` (Search Hugging Face for KCC call-log dataset mirrors)
- `$ cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad" && for r in whitesnek/punjab_kcc whitesnek/haryana_kcc; do curl -sL -m 30 "https://huggingface.co/api/datasets/$r/tree/main" | python -I -c " import json,sys d=json.load(sys.stdin) for x in d: print(s …` (List files in two KCC Hugging Face mirrors)
- `$ cd "~/Sarvam/sde/work/research/data_scout/kcc" && curl -sL -m 180 -o punjab.csv "https://huggingface.co/datasets/whitesnek/punjab_kcc/resolve/main/punjab.csv" -w "%{http_code} %{size_download}\n" && curl -sL -m 30 -o README_hf.md "https: …` (Download the Punjab KCC call-log CSV mirror)
- `$ cat "~/AppData/Local/Temp/claude/604509cd49e534d3/d6940431-3ae4-42cb-8270-a4a54efce8fe/tasks/b36pnw6ym.output" | tail -15; ls "~/Sarvam/sde/work/research/data_scout/agmarknet/pages" | wc -l` (Read the Agmarknet fetch log)

</details>

**Model:** (12 Dec 23:04)

The Agmarknet pager got 122 real rows (all of 1 Dec 2026, Onion, Maharashtra, 82 rows; plus part of 2 Dec) before a 429. That's enough for the rule demo. Now I'll profile both new samples.

<details><summary>5 tool calls</summary>

- `$ cd "~/Sarvam/sde/work/research" && python -I -c " import sys, glob, pandas as pd fs = sorted(glob.glob(sys.argv[1] + '/*.csv')) df = pd.concat([pd.read_csv(f, dtype=str) for f in fs], ignore_index=True) print(df.shape, df.columns.tolist( …` (Profile the Agmarknet onion sample)
- `$ cd "~/Sarvam/sde/work/research" && python -I -c " import sys, pandas as pd sys.stdout.reconfigure(encoding='utf-8', errors='replace') df = pd.read_csv(sys.argv[1], dtype=str) print(df.shape); print(df.columns.tolist()) df['QueryType']=df …` (Profile the Punjab KCC call-log sample)
- wrote work/research/scout_scripts/agmark_rule.py (1605 chars)
- wrote work/research/scout_scripts/kcc_rule.py (1700 chars)
- `$ cd "~/Sarvam/sde/work/research" && python -I scout_scripts/agmark_rule.py data_scout/agmarknet/pages 01/12/2026 Red 100 "Lasalgaon(Niphad)"; echo; python -I scout_scripts/kcc_rule.py data_scout/kcc/punjab.csv 2025 6 5 2 Weather` (Run the Agmarknet and KCC rule computations)

</details>

### 12 Dec 23:05 **He wrote:**

[Request interrupted by user]

