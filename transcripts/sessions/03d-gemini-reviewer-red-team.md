# Session 03d: Gemini red team as a Sarvam reviewer

- Tool: Gemini (Antigravity); model: Gemini 4 Neon (XHigh)
- Started by session 03: review the plan as an engineer who grades these take-homes
- From 13 Dec 00:13 to 13 Dec 00:16 IST
- Tool output, model reasoning and images are left out; see transcripts/README.md.

(13 Dec 00:13)

**Message from Gemini session d8892546:**

You are a senior software engineer at Sarvam AI. You helped write this take-home brief and have reviewed about 50 submissions to it. You know what the median submission looks like, and what the best one did differently. A candidate has sent you their plan BEFORE building. Tell them bluntly where it will lose points. Do not be polite and do not soften the verdict.

Read only these two files:
- the brief: `~\Sarvam\sde\Engineering take home assignment (1).pdf`
- the mail: `~\Sarvam\sde\sarvam sde assignment mail.txt`

Do not open any other file, do not browse the web, and do not call any API. Judge from the brief, the mail, the plan below and your own experience.

**The candidate's framing, in their words (order matters):**
1. "Answer the questions the person actually asks, apply the rules correctly, and make every answer easy to check." Checking is how an answer earns trust; it is not the product's headline.
2. "The rule question encodes a decision the user actually makes, and the design note says where the rule came from."

**The candidate's options (one will be built):**

### Option 1: Kisan Call Centre (KCC) Query Logs — Erlang C Shift Staffing & Weather Deflection
- **User:** Operations manager at the Chandigarh Kisan Call Centre (IFFCO Kisan Sanchar Ltd / State Nodal Cell) managing the Punjabi helpline desk (06:00–22:00, 7 days/week) who sizes monthly Farm Tele Advisor (FTA) shift rosters in a spreadsheet.
- **Dataset:** Official `data.gov.in` resource `cef25fe2-9231-4128-8aec-2c948fedd43f` (Ministry of Agriculture & Farmers Welfare, 48.36M nationwide rows 2009–2026); repo slice = Punjab 2025 (`80,613` raw rows / `80,206` after whitespace trimming and dropping 407 exact duplicates), `2025-01-01` to `2025-07-29` (Jan partial with 25 dates; Jul stops at Jul 29 with 27 dates / 20 weekdays). **Licence:** Government Open Data License – India (GODL-India) §3: *"worldwide, royalty-free, non-exclusive license to use, adapt, publish (either in original, or in adapted and/or derivative forms)... for all lawful commercial and non-commercial purposes"*, with §4(a)/§5 attribution; §6(a) exempts Personal Information. Because the raw `KccAns` column contains 1,732 rows with 10-digit mobile numbers and named officials, the committed CSV drops `KccAns` (~10 MB, 12 columns: `StateName, DistrictName, BlockName, Season, Sector, Category, Crop, QueryType, QueryText, CreatedOn, year, month`). Data traps present: 8,526 rows mention `"weather"` in `QueryText` while tagged under other `QueryType`s; 14,198 tab-padded `QueryType` values; outbound/admin rows mixed in; no call duration or abandon counts.
- **Decision & rule source:** Sizing hourly seated and rostered FTAs across two 8-hour shifts (06:00–13:59, 14:00–21:59) and quantifying shift-hours saved by offloading weather calls to an automated line. Operational need documented in ICAR-NAARM Policy Paper *Strengthening Kisan Call Centres in India* (Yashavanth et al., 2022, pp. 8, 14–17: cites 2–3 min waits driven by weather calls; recommends a separate weather line and scaling FTAs at high-volume centres). Staffing math = **Erlang C** (A.K. Erlang, 1917; standard WFM formula with user-stated parameters: 80/20 SLA, 240 s AHT, 85% max occupancy, 20% shrinkage).
- **Four questions (computed on real Punjab 2025 data):**
  1. *Lookup:* "How many Punjab KCC calls were logged in July 2025, how many weekday dates were recorded, and which hour was busiest?" → `15,323` deduped calls (`27` observed dates, `20` weekdays); busiest weekday hour `11:00–11:59` at `53.5` calls/hr.
  2. *Rule / Recommendation:* "Plan two 8-hour Punjabi FTA shifts (06:00–13:59 and 14:00–21:59) for July 2025 weekdays at 80/20 SLA, 4-minute AHT, 85% max occupancy, and 20% shrinkage, and compute the staffing saved if Weather calls are deflected to an automated voice line." → All calls: Shift A `6` seated / `8` rostered, Shift B `5` / `7` (`74` agent-hrs/day). Deflecting `QueryType == 'Weather'`: Shift A `5`/`7`, Shift B `4`/`5` (`58` agent-hrs/day; `-16` agent-hrs/day, `-3` rostered FTAs/day, `-21.6%`). Deflecting `QueryType` or `QueryText` weather: `54` agent-hrs/day (`-20` agent-hrs/day, `-27.0%`).
  3. *Cannot answer:* "What were the actual average handle time (AHT), queue wait time, and call abandonment rate on the Punjab line in July 2025?" → Logs record only `CreatedOn` timestamps of answered queries; no duration, wait time, or dropped-call field exists.
  4. *Group comparison / summary:* "Compare weekday vs weekend average daily call volume and weather-query share (both `QueryType='Weather'` and text-mentioned weather) across February–July 2025." → Peak weekday avg: Jul `567.4`/day, Feb `526.4`/day, Jun `512.5`/day; July weekends match weekdays at `568.0`/day; combined weather share peaks in Mar 2025 at `52.4%` (`35.5%` by `QueryType` alone).
- **Likely interview change:** Swap month (`July` → `February` or `June`, e.g., Feb gives `69` → `53` / `46` agent-hrs/day), swap weekday → weekend, change AHT (`240s` → `300s`) or SLA (`80/20` → `90/15`), or filter to a district (`Bathinda`).

### Option 2: Agmarknet Daily Mandi Prices — FPO Morning Dispatch Net Realization
- **User:** Marketing manager of a Farmer Producer Organisation (FPO) in Nashik district (Maharashtra) deciding each morning where to send a 100-quintal truckload of onions across nearby APMCs after deducting freight.
- **Dataset:** Directorate of Marketing & Inspection (DMI), Ministry of Agriculture & Farmers Welfare (`data.gov.in` resource `35985678-0d79-46b4-9ed6-6f13308a1d24` / `9ef84268-d588-465a-a308-a864a43d0070`), sourced via open daily GODL bronze captures (`github.com/Aanishnithin07/mandi-archive`, SHA-256 manifests). Single tested capture (`day_2026-09-22.jsonl.gz`) has `8,607` rows (`21/09/2026`, 27 states, 1,581 markets, 233 commodities, 177 KB gzipped); multi-day slice (e.g., 2–4 weeks from the same archive) would be committed for multi-date coverage (~3–5 MB compressed). **Licence:** GODL-India §3 (same clause as Option 1; mirror metadata CC BY 4.0); zero PII. Data traps present: 5 rows with `modal_price` outside `[min_price, max_price]`, decimal/unit typos (`Rs 0.07` modal price), duplicate `(market, variety)` rows across grades, renamed districts/states (`Ahilyanagar`, `Chattrapati Sambhajinagar`, `Keralam`), DD/MM/YYYY date strings, and **no mandi coordinates or freight rates in the dataset** (freight schedule is passed by the user).
- **Decision & rule source:** Choosing the dispatch APMC maximizing net realization (`modal_price − freight_per_quintal`) for a given commodity, variety, date, load size, and district freight schedule, excluding invalid prices (`modal_price <= 0` or outside `[min, max]`) and averaging multi-grade duplicates per market. Practice grounded in Maharashtra onion-belt APMC arbitrage / SFAC-eNAM FPO marketing practice (not a statutory formula).
- **Four questions (computed on real `21/09/2026` capture):**
  1. *Lookup:* "What were the min, modal, and max prices of Unhali Onion at `Lasalgaon(Vinchur)` on 21/09/2026?" → Min `Rs 1,200`, Modal `Rs 4,000`, Max `Rs 5,021`/qtl.
  2. *Rule / Recommendation:* "For a 100-quintal Unhali Onion truck at `Lasalgaon(Vinchur)` on 21/09/2026 (freight: Nashik `Rs 0`/qtl, adjacent Ahilyanagar/Pune/Chattrapati Sambhajinagar/Dhule `Rs 150`/qtl, Jalgaon `Rs 200`/qtl), which mandi gives the highest net realization and how much does it beat home?" → `#1 Dindori(Vani)` net `Rs 4,251`/qtl (`+Rs 25,100` over home `Rs 4,000`); `#2 APMC Nasik` `Rs 4,100`; `#3 Newasa(Ghodegaon)` drops from #2 raw (`Rs 4,200`) to #3 net (`Rs 4,050`) after `Rs 150` freight.
  3. *Cannot answer:* "What arrival tonnage traded at `Dindori(Vani)` on 21/09/2026, or what is today's diesel freight rate per km?" → Price table contains no arrival volume or distance/freight fields.
  4. *Group comparison / summary:* "Compare median Onion modal price across all states with at least 5 market quotes on 21/09/2026." → Highest `Keralam` (`Rs 6,200`/qtl, 12 markets) and `Tamil Nadu` (`Rs 6,150`, 87 markets); lowest `Rajasthan` (`Rs 2,700`) and `Madhya Pradesh` (`Rs 2,811`); `Maharashtra` `Rs 3,700` (23 markets).
- **Likely interview change:** Swap commodity (`Onion` → `Tomato` or `Soyabean`), variety (`Unhali` → `Red`), date, home mandi, or district freight rates.

### Option 3: Census 2011 C-17 Bilingualism/Trilingualism (Karnataka) — Exact Set-Cover Language Expansion
- **User:** Product or operations manager expanding a Karnataka citizen helpline, bank contact centre, or multilingual voice service who chooses which `k` new languages to support next to reach the most currently unserved residents.
- **Dataset:** ORGI Census of India 2011 Table C-17 Karnataka (`DDW-C17-2900.XLSX`, Catalog `PC11_C17-29`), `4,367` non-empty data rows, `17` columns (`L1/L2/L3` language codes, names, Persons/Males/Females), `111` mother tongues, `61,095,297` total Karnataka population, `345 KB`, 2011 snapshot. **Licence:** **Ambiguous / cautionary.** Related C-16 (mother tongue only, lacks L2/L3) is published on `data.gov.in` under GODL-India, whereas C-17's ORGI NADA catalog page carries no open licence and states `"© ORGI Digital Library, All Rights Reserved."` (`censusindia.gov.in` copyright policy URL returns 404). Data traps present: hierarchical blank-fill rows; L2 counts are subsets of L1 and L3 counts are subsets of `(L1, L2)` so naive sums triple-count trilinguals (must decompose into disjoint `{L1}`, `{L1,L2}`, `{L1,L2,L3}` groups); 15 years old; state-level only (no districts).
- **Decision & rule source:** Selecting the exact `k` languages that maximize newly reachable people who speak none of the baseline supported languages — exact Maximum Coverage / Set-Cover over disjoint `(L1, L2, L3)` speaker groups (standard combinatorial optimization; greedy/top-single selection fails when added languages overlap).
- **Four questions (computed on real Karnataka C-17 data):**
  1. *Lookup:* "How many people in Karnataka have Kannada as their mother tongue, and what share are bilingual?" → `40,651,090` (`66.5%` of `61,095,297`); `23.1%` bilingual (`10.0%` speak English as L2/L3).
  2. *Rule / Recommendation:* "Our Karnataka helpline already serves Kannada and English. Pick the exact 2 additional languages that maximize newly reached residents who speak neither Kannada nor English." → Baseline covers `54,632,967` (`89.42%`); exact best 2 = `('TELUGU', 'URDU')` adding `+3,468,510` residents (`95.10%` total). Picking top-2 singles `('URDU', 'HINDI')` yields `3,414,197` (`54,313` fewer due to Urdu–Hindi overlap).
  3. *Cannot answer:* "How many Kannada-only speakers live in Bengaluru Urban district today (2026)?" → C-17 has no district breakdown and no post-2011 figures.
  4. *Group comparison / summary:* "Compare bilingualism and English-speaking rates across Karnataka's top 8 mother tongues." → Konkani `87.4%` bilingual (`23.4%` English), Tulu `82.7%` (`14.0%`), Marathi `61.5%` (`8.6%`), Kannada `23.1%` (`10.0%`).
- **Likely interview change:** Swap demographic (`Persons` → `Females`), change baseline supported languages (e.g., add `HINDI`, yielding `('TELUGU', 'URDU')` `+1,694,808` for Females), or change `k` (`2` → `3`).

**The candidate's planned build (reasons left out on purpose):**

- **Stack:** Python backend; Docker Compose with two services (MCP server container + FastAPI chat service container); embedded database (DuckDB or SQLite, matched to the chosen dataset) opened strictly read-only inside the MCP server, auto-loaded idempotently from committed raw dataset files on first startup; multi-arch base images, LF line endings (`.gitattributes`), `.env.example` only.
- **MCP server & tools:** Official `mcp` Python SDK v2 (`MCPServer`, `streamable_http_app()` over Streamable HTTP between containers, serving both `2026-07-28` and `2025-11-25` clients); 4–6 `snake_case` read-only domain tools with typed inputs, `outputSchema`/`structuredContent`, and explicit `ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)`; no write tools, no generic `run_sql`; dedicated `describe_dataset` boundary tool listing schema, date bounds, valid categories, and absent fields; exact deterministic solver inside the rule tool; standardized `assumptions` echo, truncation flags, and actionable error hints listing valid values; rule source named in tool descriptions and answers.
- **Chat service & model loop:** FastAPI service calling `https://api.sarvam.ai/v2/chat/completions` (`api-subscription-key`) with DeepSeek V4.1 Flash (`deepseekv4.1-flash-1017` or `deepseekv4.1-flash-1017-interactive`, chosen by measurement); runtime tool discovery via `tools/list` with zero hardcoded tool names or schemas in the chat service; `tool_choice: auto`, `parallel_tool_calls: false`, explicit `max_tokens` and `reasoning_effort`; static system prompt + tool definitions prefix; round-trips `reasoning_content` across tool turns and follow-ups; non-streaming tool turns; single clean retry on leaked `<｜DSML｜` markup or `content: null` (`finish_reason: "length"`); explicit non-retryable HTTP `402` and auth `403` handling; multi-turn context; step limit.
- **Client:** Single static web page served by the chat service (no build step); plain-English answer and recommendation displayed first, with a collapsed "View rows & check" toggle rendering generic `structuredContent` tool calls, resolved assumptions, backing rows, and CSV export / copyable verification query; plus terminal logs; no charts, no voice I/O, no MCP Apps iframes, no auth/multi-user.
- **Candidate Tier-2 extras under consideration:** Post-response prose-vs-tool numeric grounding check (silent on match, subtle flag on mismatch); standalone live-model eval script (`low` vs `high` `reasoning_effort`, base vs interactive latency/cost/accuracy/`pass^k`).
- **Tests:** `pytest` runnable via Docker Compose with `SARVAM_API_KEY` unset; rule tested on a tiny hand-checkable fixture cross-checked against brute force; real-data tool answers checked against an independent computation; Streamable HTTP protocol test asserting `ToolAnnotations`, `outputSchema` compliance, blocked DB write, zero hardcoded tool names in chat service, idempotent first-start load, and changed-parameter variants.

Answer each point. Quote the brief sentence you rely on.
1. **The problem.** Is the framing the right reading of the brief? What does it over-weight or under-weight?
2. **Each option.** Score 1 to 5, with one line each:
   - Is the user real? Would this person actually open this data in a spreadsheet?
   - Is the decision one they actually make?
   - Is the rule real and correctly sourced?
   - Does the dataset meet the brief: shareable, at least 1,000 records, loadable on first start?
3. **Brief breaks.** Where does any option or the build break or strain a sentence of the brief?
4. **Boredom.** What in this plan have you seen 20 times? At what point would you stop reading the README?
5. **The walkthrough.** For each option: the one detail you would change in the interview to break it, and what the candidate must then be able to show.
6. **Verdict.**
   - Which option would you advance, and why?
   - What would make it the best of the 50?
   - What is the single biggest risk?

Write the full critique to `~\Sarvam\sde\work\research\REDTEAM_1.md`, at most about 1,000 words. Reply in 300 words or fewer: your verdict, the top 3 fixes, and anything that breaks the brief.

<details><summary>4 tool calls</summary>

- read Engineering take home assignment (1).pdf
- read sarvam sde assignment mail.txt
- write_file(Content=# Pre-Build Review — Sarvam SDE Intern Take-Home

Blunt verd, Overwrite=True, Path=~\Sarvam\sde\work)
- send_message(Message=Full review written to `~\Downloads\DSA, Recipient=d8892546-58f5-465c-826c-97b8c288db52)

</details>

**Model:** (13 Dec 00:16)

Completed review, saved to [REDTEAM_1.md](file:///~/Downloads/DSA%20TRACKER/Sarvam/sde/work/research/REDTEAM_1.md), and sent the summary to parent agent `d8892546-58f5-465c-826c-97b8c288db52`.

