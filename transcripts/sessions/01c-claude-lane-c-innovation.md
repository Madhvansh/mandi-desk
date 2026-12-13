# Session 01c: research lane C (innovation scan)

- Tool: Claude Code; model: Claude Opus 5.5
- Agent started by session 01: ways to make answers over data trustworthy
- From 12 Dec 22:43 to 12 Dec 23:05 IST
- Tool output, model reasoning and images are left out; see transcripts/README.md.

### 12 Dec 22:43 **He wrote:**

You are the innovation-scan lane for a take-home assignment for the Sarvam AI SDE Intern role (deadline Sun 13 Dec 2026 18:00 IST; today is Sat 12 Dec 2026). Read the brief first, sentence by sentence: ~\Sarvam\sde\work\00_BRIEF_LAW.md

The app: a chat client for "a person who usually opens a spreadsheet to answer questions", powered by DeepSeek V4.1 Flash (model id deepseekv4.1-flash-1017, OpenAI-compatible tool calling at https://api.sarvam.ai/v2/chat/completions), backed by an MCP server with read-only domain tools over a dataset. The brief keeps returning to one thing: checking answers against the data ("how you checked the result", "show how you checked the answer against the dataset", "a test that checks a tool's answer against known data", "show that the rule works on a small, known input", and in the interview they change a month or category and ask how you'd check the new answer). Our working thesis: spreadsheet users trust spreadsheets because they can see the rows, see the formula, and change an input and watch the output change; a chat app loses all three; the design should restore them while keeping natural language. Test that thesis, do not just decorate it.

Research, with a URL and date for every claim:
1. Trust and verification in data-chat products, 2025-2026: Excel Copilot / Agent Mode, Gemini in Sheets, Julius AI, Hex, Rows, Quadratic, Databricks Genie, Snowflake Cortex Analyst, ThoughtSpot Spotter. How do they show provenance or let users verify? What do users complain about (wrong numbers, opaque answers)? What has NOT been done well?
2. Research on grounded table QA and numeric hallucination: program-of-thought / executable answers, attributable answers with cell citations, semantic layers vs text-to-SQL accuracy, post-hoc number checking of LLM prose against tool outputs, LLM + exact solver (OR-Tools, ILP, DP) for constraint questions and how to expose a solver as a tool.
3. MCP tool design, current state (Dec 2026): latest spec version and features that matter here (structuredContent/outputSchema, tool annotations such as readOnlyHint, resource links, elicitation, MCP Apps / UI resources), the Python SDK (mcp / FastMCP) and Streamable HTTP status, Anthropic's "Writing effective tools for agents" guidance, how to evaluate tool design (tool-selection accuracy evals), and any public reports of DeepSeek V4 / V4.1 tool-calling quirks (malformed arguments, reasoning_content handling in tool loops, streaming tool calls).
4. What will most candidates build? Describe the median submission and the top-10% submission for this brief, so we can see where real differentiation is possible.

Then produce 10-12 candidate signature features for our app. For each: what it is (2 lines), which brief sentence it serves (ID from the brief file), evidence it matters, build effort in hours, risk (including any way it could break a brief sentence, e.g. a deterministic router would break B16 "let the model select a tool"), and how we would MEASURE that it works. Rank them by value to a Sarvam engineering reviewer per hour of effort. Be blunt about which ideas are gimmicks.

Rules: prefer WebSearch/WebFetch; no Chrome needed. Timebox about 60 minutes.

Deliverable: write ~\Sarvam\sde\work\research\C_INNOVATION_SCAN.md (tight; tables welcome). Then reply with at most 300 words: the top 5 features with effort and how to measure each, plus the 2 ideas you would kill and why.

**Model:** (12 Dec 22:43)

I'll start by reading the brief.

<details><summary>2 tool calls</summary>

- read work/00_BRIEF_LAW.md
- listed **/*

</details>

**Model:** (12 Dec 22:43)

I'll run the first batch of searches in parallel, covering the products and MCP spec.

<details><summary>43 tool calls</summary>

- web search: Excel Copilot Agent Mode accuracy wrong numbers verification 2026
- web search: Databricks Genie trust "show SQL" benchmark accuracy verified answers 2026
- web search: Model Context Protocol specification latest version 2026 changelog
- web search: Snowflake Cortex Analyst verified query repository semantic model accuracy text-to-SQL
- fetched https://modelcontextprotocol.io/specification/2026-07-28/changelog
- web search: MCP Python SDK v2 release FastMCP 2026-07-28 spec support Streamable HTTP stateless
- web search: DeepSeek V4 tool calling reasoning_content must be passed back tool calls error 400
- web search: Anthropic "Writing effective tools for agents" evaluation tool descriptions namespacing response format
- fetched https://github.com/modelcontextprotocol/python-sdk/releases
- fetched https://modelcontextprotocol.io/specification/2026-07-28/server/tools
- fetched https://www.anthropic.com/engineering/writing-tools-for-agents
- web search: MCP Apps extension ui:// resource "io.modelcontextprotocol/ui" official extension 2026 interactive UI tools
- fetched https://py.sdk.modelcontextprotocol.io/migration/
- web search: Julius AI wrong answers hallucinated numbers reviews code transparency 2026
- web search: Gemini in Google Sheets "=AI" function accuracy citations source cells 2026 complaints
- web search: ThoughtSpot Spotter trust "search tokens" verify answer explainability 2026
- web search: Hex Magic notebook agent trust "threads" show cells verify answers semantic model 2026
- web search: Quadratic spreadsheet AI "code in cells" verify AI answers Python formulas 2026
- web search: Rows AI analyst spreadsheet chat formulas transparency 2026
- web search: Copilot Excel Analyst agent users complain wrong totals opaque reddit 2026
- web search: table question answering cell-level attribution citations LLM benchmark arxiv 2025
- web search: LLM numeric hallucination verify numbers in generated text against tool output post-hoc check arxiv
- web search: dbt Labs semantic layer benchmark text-to-SQL accuracy 2026 LLM
- web search: LLM optimization modeling OR-Tools solver tool calling exact knapsack constraint LLM fails arithmetic arxiv 2025 2026
- fetched https://arxiv.org/abs/2509.06902
- fetched https://arxiv.org/abs/2608.24145
- fetched https://arxiv.org/abs/2604.25149
- web search: DeepSeek V4 Flash tool calls malformed JSON arguments DSML leaked in content streaming tool_calls bug
- web search: "DeepSeek V4.1" tool calling
- web search: Sarvam Token Factory DeepSeek V4.1 Flash API docs
- fetched https://docs.sarvam.ai/api/token-factory/models/deepseek-v4.1-flash-1017
- fetched https://github.com/nexu-io/open-design/issues/9427
- web search: github Sarvam take-home MCP chat app docker compose deepseek Token Factory SARVAM_API_KEY
- web search: MCP tool selection accuracy benchmark 2026 MCP-Bench LiveMCPBench tool count degradation
- web search: "Program of Thoughts" OR "Binder" table QA executable answers SQL python accuracy versus chain of thought numeric reasoning
- web search: "How Do Analysts Understand and Verify AI-Assisted Data Analyses" CHI 2024 findings procedure-oriented data-oriented
- web search: ColDeco end-user spreadsheet inspection tool AI-generated code helper columns Microsoft Research co-audit
- web search: Panko spreadsheet error research percentage of spreadsheets contain errors overconfidence
- web search: Microsoft "Vibe working" Agent Mode Excel SpreadsheetBench 57.2% announcement September 2025
- web search: Kazemitabaar "Improving Steering and Verification in AI-Assisted Data Analysis" stepwise phasewise results UIST 2024
- web search: build MCP server SQLite chatbot tutorial run_sql tool Streamlit chat client 2026
- fetched https://arxiv.org/abs/2604.20070
- fetched https://arxiv.org/abs/2211.12588

</details>

### 12 Dec 23:05 **He wrote:**

[Request interrupted by user for tool use]

