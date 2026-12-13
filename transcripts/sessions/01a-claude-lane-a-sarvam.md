# Session 01a: research lane A (Sarvam engineering and reviewers)

- Tool: Claude Code; model: Claude Opus 5.5
- Agent started by session 01: what Sarvam builds and how its engineers evaluate
- From 12 Dec 22:43 to 12 Dec 23:05 IST
- Tool output, model reasoning and images are left out; see transcripts/README.md.

### 12 Dec 22:43 **He wrote:**

You are a research lane for a take-home assignment for the Sarvam AI SDE Intern role (deadline Sun 13 Dec 2026 18:00 IST; today is Sat 12 Dec 2026). Read these first:
- The brief, sentence by sentence: ~\Sarvam\sde\work\00_BRIEF_LAW.md
- Existing company intel (do NOT redo it; build on it): ~\Sarvam\interview prep\02_SARVAM_COMPANY_AND_PRODUCTS.md

The assignment: build a chat app (DeepSeek V4.1 Flash via Sarvam Token Factory) backed by an MCP server over a spreadsheet-like dataset. The mail came from Vansh Choudha (Strategy & Ops) with two people cc'd: "Bedanta" and "Mayur" (both at sarvam.ai, very likely the engineers who will review the submission).

Find out, with a URL and date for every fact:
1. The SDE / Software Engineer Intern role at Sarvam: public JD(s) (sarvam.ai careers, Ashby/Lever/Greenhouse/Wellfound, LinkedIn posts). Stack, teams (Token Factory, Voice Agents/Samvaad, Indus, Cowork, Arya, platform), what they say they want.
2. Who "Bedanta" and "Mayur" at Sarvam are: public professional info only (LinkedIn titles via search snippets, GitHub, talks, blog posts, X). What they work on. Do not contact anyone. If unsure of identity, say so.
3. MCP at Sarvam: Voice Agents MCP integration (changelog 31 Oct 2026: workspace MCP / custom MCP server address). Which transport (Streamable HTTP? SSE?), auth (headers? OAuth?), limits, whether a self-serve account can attach a custom MCP server URL, and what it would take to attach a public MCP server (via a tunnel) to a Sarvam voice agent. Also any MCP server Sarvam itself publishes (docs MCP, sarvam-mcp, etc.) and MCP in Indus/Cowork/Arya.
4. Sarvam engineering writing on tool calling, agents, evals, latency: Sarvam-105B tool-use benchmarks (tau-bench, BFCL, banking), the 105B-1711 post, Token Factory launch post (16 Nov 2026), anything on DeepSeek V4.1 Flash on Token Factory, structured outputs, reliability. What do THEY measure and value?
5. Sarvam's GitHub org (github.com/sarvamai and any cookbook): notable repos, languages, SDK patterns, and especially any official example of a tool-calling chat app, MCP server, or Token Factory cookbook. If an official MCP chat-app example exists, describe it precisely (we must not look derivative of it, and should align with its conventions).
6. What Sarvam's founders/engineers say they want in engineers and interns (posts, interviews, hiring pages).

Rules: prefer WebSearch/WebFetch. Use Claude in Chrome only if a page needs login (load its tools in ONE ToolSearch call, open your own new tab, close it when done; never trigger dialogs). Public information only. Timebox about 60 minutes.

Deliverable: write ~\Sarvam\sde\work\research\A_SARVAM_ENGINEERING.md (at most about 1200 words, every fact with URL and date, mark guesses as guesses). Then reply with at most 300 words: the 6 findings that should most change how we design or frame the submission, each with its source.

**Model:** (12 Dec 22:43)

I'll start by reading the brief and existing intel.

<details><summary>22 tool calls</summary>

- read work/00_BRIEF_LAW.md
- read [a file outside this project]
- `$ ls -la "~/Sarvam/sde/work/" "~/Sarvam/sde/work/research/" 2>&1; ls -la "~/Sarvam/" 2>&1 | head -50` (List Sarvam work and research folders)
- `$ ls -la "~/Sarvam/interview prep/" "~/Sarvam/sde/"; grep -n -i -E "mcp|tau|bfcl|1711|token factory|github|bedanta|mayur|cookbook" "~/Sarvam/INTERVIEW_DE …` (List prep folders and grep prior intel for key terms)
- `$ cat "~/Sarvam/sde/sarvam sde assignment mail.txt"; echo ----; cat "~/Sarvam/sde/[his notes from the HR call]"; echo ----; cat "~/ …` (Read assignment mail, HR note, round1 intel)
- web search: Sarvam AI SDE intern software engineer intern job description
- [a Sarvam employee's background, removed as personal information]
- [a Sarvam employee's background, removed as personal information]
- fetched https://docs.sarvam.ai/changelog
- fetched https://docs.sarvam.ai/changelog
- web search: docs.sarvam.ai voice agents MCP integration custom MCP server
- fetched https://github.com/sarvamai
- fetched https://github.com/orgs/sarvamai/repositories?type=all
- fetched https://github.com/sarvamai/sarvam-mcp
- web search: docs.sarvam.ai voice agents integrations MCP "endpoint URL" OAuth headers custom server
- fetched https://docs.sarvam.ai/llms.txt
- fetched https://docs.sarvam.ai/voice-agents/build/tools
- `$ cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad" 2>/dev/null || mkdir -p "~/AppData/Local/Temp/claude/s/263327050939/scratchpad" && cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad"; curl -s -i -m 3 …` (Initialize Sarvam public docs MCP server)
- fetched https://docs.sarvam.ai/cowork/build/connectors.md
- fetched https://www.sarvam.ai/blogs/sarvam-105b-1711
- `$ cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad"; curl -s -m 30 -X POST https://docs.sarvam.ai/_mcp/server -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" -H "MCP-Protocol-Version: 2025-06-18" -d '{"jsonrpc":"2.0 …` (List tools on Sarvam docs MCP server)
- `$ cd "~/AppData/Local/Temp/claude/s/263327050939/scratchpad"; cat > mcpq.sh <<'EOF' #!/bin/sh # usage: mcpq.sh TOOL JSON_ARGS curl -s -m 60 -X POST https://docs.sarvam.ai/_mcp/server -H "Content-Type: application/json" -H "Accept: application/json, text/event-s …` (Search Sarvam docs MCP for custom MCP integration)

</details>

### 12 Dec 23:05 **He wrote:**

[Request interrupted by user]

