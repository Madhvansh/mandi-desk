#!/usr/bin/env python3
"""Make the coding-agent transcripts shareable. The brief says: "Remove credentials and unrelated personal
information before sharing."

    python scripts/scrub_transcripts.py transcripts/.private/manifest.json

transcripts/.private/ is git-ignored. It holds:
  manifest.json  the session logs on this laptop, with tool, model and purpose (see the example in --help);
  redact.txt     exact strings to remove, one per line, matched case-insensitively;
  drop.txt       regular expressions; a paragraph that matches one is removed whole;
  people.txt     other people's details: lines "name <regex>", "cue <regex>", "keep <regex>". A paragraph or list item
                 that names one of them and has a cue (past employers, education, a social profile, a guess about what
                 they value, a web search on them) is replaced by PERSON, unless a keep pattern matches.

Kept: every prompt, every model reply, the answers given in question dialogs, and each tool call in one line.
Removed: tool output (it holds whole files, some from outside this project), model reasoning, context summaries,
system reminders, every image (screenshots show account details), credentials, emails, phone numbers, files outside
this project, and the private strings and paragraphs. Afterwards the script scans its own output for anything
that still looks private and writes the hits to transcripts/.private/scan.txt for a human read.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import pathlib
import re
import sys

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
ROOT = pathlib.Path(__file__).resolve().parents[1]

KEY_PATTERNS = [
    (re.compile(r"sk-[A-Za-z0-9_\-]{16,}"), "[API key removed]"),
    (re.compile(r"gsk_[A-Za-z0-9]{16,}"), "[API key removed]"),
    (re.compile(r"AIza[0-9A-Za-z_\-]{30,}"), "[API key removed]"),
    (re.compile(r"\b579b[0-9a-f]{20,}\b"), "[API key removed]"),
    (re.compile(r"(?i)((?:api|subscription)[-_ ]?key|secret|token|password)(\s*[:=]\s*[\"']?)([A-Za-z0-9_\-]{16,})"),
     r"\1\2[removed]"),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
EMAIL_OK = {"noreply@anthropic.com"}
PHONE = re.compile(r"(?<![\d.])(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?![\d.])")
ORG_ID = re.compile(r"(?i)\borg(?:ani[sz]ation)?[\s_\-]?id\b\W{0,4}(?=[A-Za-z\-]*\d)[A-Za-z0-9\-]{6,}")
LONG_TOKEN = re.compile(r"(?<![A-Za-z0-9_\-/])(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{32,}(?![A-Za-z0-9_\-])")
def secret_like(tok: str) -> bool:
    """A long run with letters and digits and no separator for 20+ characters (file names and ids have short parts)."""
    return not HEXISH.match(tok) and any(len(seg) >= 20 and re.search(r"\d", seg) and re.search(r"[A-Za-z]", seg)
                                         for seg in re.split(r"[-_]", tok))


HEXISH = re.compile(r"^(?:[0-9a-f]{32,}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$", re.I)
PERSON = "[a Sarvam employee's background, removed as personal information]"
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
PROJECT_HINTS = ("sarvam/sde", "sarvam\\sde", "sarvam\\\\sde", "mandi-desk", "madhvansh's idea for sde sarvam",
                 "/scratchpad/", "\\scratchpad\\")
PRIVATE_HINTS = (".claude", "\\memory\\", "/memory/", "memory.md", ".gemini", "appdata\\roaming", "history.jsonl")


class Scrubber:
    def __init__(self, private: pathlib.Path, env_file: pathlib.Path | None):
        self.exact = []
        if env_file and env_file.exists():                       # the real keys, matched exactly, never printed
            for line in env_file.read_text(encoding="utf-8").splitlines():
                k, _, v = line.partition("=")
                if v.strip() and k.strip().endswith(("KEY", "TOKEN", "SECRET")):
                    self.exact.append((v.strip(), f"[{k.strip()}]"))
        f = private / "redact.txt"
        self.redact = []                                         # "string" or "string => replacement"
        for line in (f.read_text(encoding="utf-8").splitlines() if f.exists() else []):
            if line.strip() and not line.startswith("#"):
                a, _, b = line.partition("=>")
                self.redact.append((a.strip(), b.strip() or "[removed]"))
        self.redact.sort(key=lambda x: len(x[0]), reverse=True)
        f = private / "drop.txt"
        self.drop = [re.compile(s.strip(), re.I) for s in f.read_text(encoding="utf-8").splitlines()
                     if s.strip() and not s.startswith("#")] if f.exists() else []
        f = private / "people.txt"
        self.people: dict[str, list] = {"name": [], "cue": [], "keep": []}
        for line in (f.read_text(encoding="utf-8").splitlines() if f.exists() else []):
            kind, _, rx = line.strip().partition(" ")
            if kind in self.people and rx.strip():
                self.people[kind].append(re.compile(rx.strip(), re.I))
        self.counts: dict[str, int] = {}
        self.dropped: list[str] = []                             # what was removed, for the private log

    def _n(self, what: str, k: int = 1):
        self.counts[what] = self.counts.get(what, 0) + k

    def text(self, s: str) -> str:
        if not s:
            return s
        # local folders: the reader needs the project-relative part only ("~/Sarvam/sde/mandi-desk/...")
        for rx, rep in LOCAL_PATHS:
            s, k = rx.subn(rep, s)
            self._n("local path", k)
        for v, label in self.exact:
            if v in s:
                self._n("credential", s.count(v))
                s = s.replace(v, label)
        for rx, rep in KEY_PATTERNS:
            s, k = rx.subn(rep, s)
            self._n("credential", k)
        s = EMAIL.sub(lambda m: m.group(0) if m.group(0).lower() in EMAIL_OK else self._tag("email", "[email removed]"), s)
        s = PHONE.sub(lambda m: self._tag("phone", "[phone removed]"), s)
        s = ORG_ID.sub(lambda m: self._tag("org id", "[org id removed]"), s)
        s = LONG_TOKEN.sub(lambda m: self._tag("token-like string", "[removed]") if secret_like(m.group(0)) else m.group(0), s)
        for r, label in self.redact:
            s, k = re.subn(re.escape(r), lambda m, lab=label: lab, s, flags=re.I)
            self._n("private string", k)
        if self.people["name"]:
            s = "\n".join(self._person_line(line) for line in s.split("\n"))
        if self.drop:
            s = "\n".join(self._drop_line(line) for line in s.split("\n"))
        return s

    def _person_line(self, line: str) -> str:
        """A paragraph or list item about a named person's background goes whole; the mail's plain facts stay."""
        p = self.people
        if not any(r.search(line) for r in p["name"]) or not any(r.search(line) for r in p["cue"]) \
                or any(r.search(line) for r in p["keep"]):
            return line
        self._n("person's background")
        self.dropped.append("person: " + line.strip()[:240])
        return re.match(r"^(\s*(?:[-*>]\s+|\d+\.\s+)*)", line).group(1) + PERSON

    def _drop_line(self, line: str) -> str:
        """Remove the sentences that match a drop pattern; a line that is mostly such sentences goes whole."""
        if not any(rx.search(line) for rx in self.drop):
            return line
        lead = re.match(r"^(\s*(?:[-*>]\s+|\d+\.\s+)*)", line).group(1)
        sents = re.split(r"(?<=[.!?;])\s+", line[len(lead):])
        bad = [x for x in sents if any(rx.search(x) for rx in self.drop)]
        kept = [x for x in sents if x not in bad]
        self.dropped.append(" | ".join(b.strip()[:240] for b in bad))
        if not kept or sum(map(len, bad)) > 0.6 * sum(map(len, sents)):
            self._n("line")
            return lead + "_[removed: an unrelated personal matter]_"
        self._n("sentence", len(bad))
        return lead + " ".join(kept) + " _[one sentence removed]_"

    def _tag(self, what, rep):
        self._n(what)
        return rep


def ist(ts) -> dt.datetime | None:
    if not ts:
        return None
    return dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(IST)


def outside_project(path: str) -> bool:
    p = path.replace("\\\\", "\\").lower()
    if any(h in p for h in PRIVATE_HINTS):
        return True
    if not re.match(r"^([a-z]:[\\/]|/c/|/|~)", p):                  # relative paths are inside the project
        return False
    return not any(h in p for h in PROJECT_HINTS)


LOCAL_PATHS = [
    (re.compile(r"(?:/c|c:)[\\/]{1,2}users[\\/]{1,2}[^\\/\s\"'`]+[\\/]{1,2}downloads[\\/]{1,2}dsa tracker(?=[\\/\"'`\s]|$)", re.I), "~"),
    (re.compile(r"(?:/c|c:)[\\/]{1,2}users[\\/]{1,2}[^\\/\s\"'`]+(?=[\\/])", re.I), "~"),
    (re.compile(r"\bDSA TRACKER\b", re.I), "~"),
]


def short_path(path: str) -> str:
    if outside_project(path):
        return "[a file outside this project]"
    p = path.replace("\\\\", "\\").replace("\\", "/")
    for marker in ("Sarvam/sde/", "scratchpad/"):
        if marker in p:
            return ("scratch/" if marker == "scratchpad/" else "") + p.split(marker, 1)[1]
    return p


def one_line(name: str, a: dict) -> str | None:
    a = a or {}
    if name in ("Bash", "PowerShell", "run_command"):
        cmd = str(a.get("command") or a.get("CommandLine") or "")
        low = cmd.lower()
        if any(h in low for h in PRIVATE_HINTS) or "history.jsonl" in low:
            return "ran a command on local agent settings or memory (omitted)"
        cmd = re.sub(r"\s+", " ", cmd).strip()
        desc = a.get("description")
        return f"`$ {cmd[:280]}{' …' if len(cmd) > 280 else ''}`" + (f" ({desc})" if desc else "")
    if name in ("Read", "read_file", "view_file"):
        return f"read {short_path(str(a.get('file_path') or a.get('Path') or a.get('AbsolutePath') or ''))}"
    if name in ("Write", "write_to_file"):
        body = a.get("content") or a.get("CodeContent") or ""
        return f"wrote {short_path(str(a.get('file_path') or a.get('TargetFile') or ''))} ({len(body)} chars)"
    if name in ("Edit", "replace_file_content", "multi_replace_file_content"):
        return f"edited {short_path(str(a.get('file_path') or a.get('TargetFile') or ''))}"
    if name in ("Grep", "grep_search"):
        return f"searched for `{str(a.get('pattern') or a.get('Query') or '')[:80]}` in {short_path(str(a.get('path') or a.get('SearchPath') or '.'))}"
    if name in ("Glob", "list_dir", "find_by_name"):
        return f"listed {short_path(str(a.get('pattern') or a.get('DirectoryPath') or a.get('SearchDirectory') or ''))}"
    if name == "Agent":
        return f"started an agent: {a.get('description', '')}\n\n  > " + \
            str(a.get("prompt", ""))[:1500].replace("\n", "\n  > ") + (" …" if len(str(a.get("prompt", ""))) > 1500 else "")
    if name == "AskUserQuestion":
        return "asked him: " + " | ".join(q.get("question", "") for q in a.get("questions", []))
    if name in ("WebSearch", "search_web"):
        return f"web search: {a.get('query') or a.get('Query')}"
    if name in ("WebFetch", "read_url_content"):
        return f"fetched {a.get('url') or a.get('Url')}"
    if name in ("ToolSearch", "update_focus", "TaskStop", "TaskOutput"):
        return None
    keys = ", ".join(f"{k}={str(v)[:60]}" for k, v in list(a.items())[:3])
    return f"{name}({keys})"


def paste_marked(text: str) -> str:
    def rep(m):
        body = m.group(1).strip()
        return "\n\n**[Pasted in by him]**\n\n> " + body.replace("\n", "\n> ") + "\n"
    return re.sub(r"<pasted_content[^>]*>(.*?)</pasted_content[^>]*>", rep, text, flags=re.S)


def read_claude(path: str):
    """Claude Code session log -> events (time, who, text)."""
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        t = ist(d.get("timestamp"))
        msg = d.get("message") or {}
        a = d.get("attachment") or {}
        if d.get("type") == "attachment" and a.get("type") == "queued_command" and (a.get("origin") or {}).get("kind") == "human":
            p = a.get("prompt")                                  # a message he typed while the model was working
            items = [{"type": "text", "text": p}] if isinstance(p, str) else (p if isinstance(p, list) else [])
            texts = [it.get("text", "") for it in items if isinstance(it, dict) and it.get("type") == "text"]
            images = sum(1 for it in items if isinstance(it, dict) and it.get("type") == "image")
            p = re.sub(r"\[Image #\d+\]", "[image removed]", REMINDER.sub("", "\n".join(texts)).strip())
            if images:
                p = (p + "\n\n" if p else "") + f"[{images} image{'s' if images > 1 else ''} removed]"
            if p and not p.startswith(("<task-notification", "<local-command", "<command-")):
                yield t, "user", paste_marked(p)
            continue
        if d.get("type") == "user":
            if d.get("isCompactSummary"):
                yield t, "note", "Claude Code ran out of context here and inserted its own summary of the earlier conversation (omitted)."
                continue
            if d.get("isMeta"):
                continue
            r = d.get("toolUseResult")
            if isinstance(r, dict) and isinstance(r.get("answers"), dict):
                for q, ans in r["answers"].items():
                    yield t, "answer", f"**Question:** {q}\n\n**His answer:** {ans}"
                continue
            c = msg.get("content")
            items = [{"type": "text", "text": c}] if isinstance(c, str) else (c or [])
            texts, images = [], 0
            for it in items:
                if not isinstance(it, dict):
                    continue
                if it.get("type") == "text":
                    texts.append(it.get("text", ""))
                elif it.get("type") == "image":
                    images += 1
            text = REMINDER.sub("", "\n".join(texts)).strip()
            text = re.sub(r"\[Image #\d+\]", "[image removed]", text)
            if images:
                text = (text + "\n\n" if text else "") + f"[{images} image{'s' if images > 1 else ''} removed]"
            if not text or text.startswith(("<local-command", "<command-message", "<task-notification")):
                continue
            m = re.match(r"<command-name>(.*?)</command-name>", text)
            if m:
                yield t, "user", f"(typed the command {m.group(1)})"
                continue
            if text.startswith("Your claude.ai usage limit has reset"):
                yield t, "note", "The usage limit reset; Claude Code resumed the task."
                continue
            yield t, "user", paste_marked(text)
        elif d.get("type") == "assistant":
            for it in msg.get("content") or []:
                if it.get("type") == "text" and it.get("text", "").strip():
                    yield t, "model", it["text"].strip()
                elif it.get("type") == "tool_use":
                    s = one_line(it.get("name", ""), it.get("input") or {})
                    if s:
                        yield t, "tool", s


def read_antigravity(brain: str):
    """Antigravity (Gemini) session log -> events."""
    base = os.path.join(brain, ".system_generated", "logs", "chunks")
    sub = "transcript_full" if glob.glob(os.path.join(base, "transcript_full", "*.jsonl")) else "transcript"
    for f in sorted(glob.glob(os.path.join(base, sub, "*.jsonl"))):
        for line in open(f, encoding="utf-8", errors="replace"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            t, typ, c = ist(d.get("created_at")), d.get("type"), d.get("content") or ""
            if typ == "USER_INPUT":
                m = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", c, re.S)
                text = (m.group(1) if m else c).strip()
                if d.get("media"):
                    text += f"\n\n[{len(d['media']) if isinstance(d['media'], list) else 1} image(s) removed]"
                yield t, "user", paste_marked(text)
            elif typ == "SYSTEM_MESSAGE" and "[Message]" in c:
                m = re.search(r"sender=([0-9a-f\-]+).*?content=(.*?)(?:</SYSTEM_MESSAGE>|$)", c, re.S)
                if m:
                    yield t, "peer", f"**Message from Gemini session {m.group(1)[:8]}:**\n\n" + m.group(2).strip()
            elif typ == "PLANNER_RESPONSE":
                if isinstance(c, str) and c.strip():
                    yield t, "model", c.strip()
                for call in d.get("tool_calls") or []:
                    s = one_line(call.get("name", ""), call.get("args") or {})
                    if s:
                        yield t, "tool", s


WHO = {"user": "**He wrote:**", "model": "**Model:**", "answer": "**Answer in a question dialog:**",
       "peer": "", "note": "_Note:_"}


def render(sess: dict, events: list, scrub: Scrubber) -> tuple[str, dict]:
    out = [f"# {sess['title']}", "",
           f"- Tool: {sess['tool']}; model: {sess['model']}",
           f"- {sess['purpose']}"]
    times = [t for t, _, _ in events if t]
    if times:
        out.append(f"- From {times[0]:%d %b %H:%M} to {times[-1]:%d %b %H:%M} IST")
    out += ["- Tool output, model reasoning and images are left out; see transcripts/README.md.", ""]
    stats = {"prompts": 0, "replies": 0, "tool calls": 0, "answers": 0}
    pending_tools: list[str] = []

    def flush():
        if pending_tools:
            out.append("<details><summary>" + f"{len(pending_tools)} tool call{'s' if len(pending_tools) > 1 else ''}" +
                       "</summary>\n\n" + "\n".join(f"- {scrub.text(x)}" for x in pending_tools) + "\n\n</details>\n")
            pending_tools.clear()

    for t, who, text in events:
        if who == "tool":
            pending_tools.append(text)
            stats["tool calls"] += 1
            continue
        flush()
        stats.update({k: stats[k] + 1 for k, w in (("prompts", "user"), ("replies", "model"), ("answers", "answer")) if who == w})
        stamp = f"{t:%d %b %H:%M}" if t else ""
        out.append(f"### {stamp} {WHO[who]}".rstrip() if who in ("user", "answer") else f"{WHO[who]} ({stamp})" if WHO[who] else f"({stamp})")
        out.append("")
        out.append(scrub.text(text))
        out.append("")
    flush()
    return "\n".join(out) + "\n", stats


WATCH_DEFAULT = ["interview", "stipend", "salary", "ctc", "lpa", "offer letter", "compensation", "sister", "brother",
                 "father", "mother", "relative", "cgpa", "resume", "password", "@gmail", "org id"]


def scan(files: list[pathlib.Path], private: pathlib.Path) -> tuple[dict, list[str]]:
    watch = list(WATCH_DEFAULT)
    f = private / "watch.txt"
    if f.exists():
        watch += [w.strip().lower() for w in f.read_text(encoding="utf-8").splitlines() if w.strip() and not w.startswith("#")]
    rx = {"email": EMAIL, "phone": PHONE, "token-like": LONG_TOKEN}
    counts, hits = {}, []
    for p in files:
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            low = line.lower()
            for name, r in rx.items():
                for m in r.finditer(line):
                    s = m.group(0)
                    if name == "email" and s.lower() in EMAIL_OK or name == "token-like" and not secret_like(s):
                        continue
                    counts[name] = counts.get(name, 0) + 1
                    hits.append(f"{p.name}:{i}: [{name}] {line.strip()[:200]}")
            for w in watch:
                if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
                    counts[w] = counts.get(w, 0) + 1
                    hits.append(f"{p.name}:{i}: [{w}] {line.strip()[:200]}")
    return counts, hits


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest")
    ap.add_argument("--out", default=str(ROOT / "transcripts"))
    ap.add_argument("--env", default=None, help=".env with the real keys, to match them exactly")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    man_path = pathlib.Path(args.manifest)
    private = man_path.parent
    man = json.loads(man_path.read_text(encoding="utf-8"))
    out = pathlib.Path(args.out)
    (out / "sessions").mkdir(parents=True, exist_ok=True)
    scrub = Scrubber(private, pathlib.Path(args.env) if args.env else None)
    index_rows, written, located = [], [], {}
    for sess in man["sessions"]:
        if sess["kind"] == "markdown":                          # a chat export that is already a document
            body = pathlib.Path(sess["path"]).read_text(encoding="utf-8")
            events = []
            stats = {"prompts": len(re.findall(r"^### Madhvansh", body, re.M)), "replies": 0, "tool calls": 0, "answers": 0}
            text = "\n".join([f"# {sess['title']}", "", f"- Tool: {sess['tool']}; model: {sess['model']}", f"- {sess['purpose']}",
                              f"- {sess.get('when', '')} IST", "- A compilation of the chat he exported; images are left out. "
                              "Removed parts are marked in brackets where they were.", "", scrub.text(body)]) + "\n"
        else:
            reader = read_claude if sess["kind"] == "claude" else read_antigravity
            events = list(reader(sess["path"]))
            text, stats = render(sess, events, scrub)
        name = f"{sess['id']}-{re.sub(r'[^a-z0-9]+', '-', sess['slug'].lower()).strip('-')}.md"
        p = out / "sessions" / name
        p.write_text(text, encoding="utf-8")
        written.append(p)
        times = [t for t, _, _ in events if t]
        index_rows.append((sess, name, times[0] if times else None, times[-1] if times else None, stats))
        tl = text.splitlines()
        for dec in man.get("decisions", []):                    # find each decision's verbatim words and line
            if dec["id"] in located or dec.get("session") not in (None, sess["id"]):
                continue
            for i, line in enumerate(tl, 1):
                if dec.get("quote_from_log") and dec.get("kind") != "prompt" and not line.startswith("**Question:**"):
                    continue
                if dec["find"].lower() in line.lower() and dec.get("kind") == "prompt":
                    located[dec["id"]] = (name, i, line)
                    break
                if dec["find"].lower() in line.lower():
                    j = next((k for k in range(i - 1, min(i + 6, len(tl))) if tl[k].startswith("**His answer:**")), None)
                    located[dec["id"]] = (name, (j + 1) if j is not None else i, tl[j] if j is not None else line)
                    break
    lines = ["# Transcripts", "",
             "Every coding-agent session used for this take-home, made shareable by `scripts/scrub_transcripts.py`.", "",
             "Kept: every prompt, every model reply, every answer given in a question dialog, and each tool call "
             "in one line. Left out: tool output (it holds whole files, some from outside this project), model "
             "reasoning, context summaries, system reminders, and images. Credentials, emails, phone numbers and "
             "unrelated personal details are removed. Text he pasted in from another model is marked "
             "**[Pasted in by him]**.", "",
             "## Sessions", "",
             "| file | tool and model | when (IST) | purpose | prompts | tool calls |",
             "| --- | --- | --- | --- | --- | --- |"]
    for sess, name, t0, t1, st in index_rows:
        when = sess.get("when") or (f"{t0:%d %b %H:%M} to {t1:%H:%M}" if t0 and t1 and t0.date() == t1.date() else
                                    f"{t0:%d %b %H:%M} to {t1:%d %b %H:%M}" if t0 and t1 else "")
        lines.append(f"| [{name}](sessions/{name}) | {sess['tool']}, {sess['model']} | {when} | {sess['purpose']} | "
                     f"{st['prompts'] + st['answers']} | {st['tool calls']} |")
    for extra in man.get("not_here", []):
        lines.append(f"| not in this folder | {extra['tool']} | {extra.get('when', '')} | {extra['purpose']} | | |")
    if man.get("decisions"):
        lines += ["", "## Decisions he made", "",
                  "Each one in his words, copied from the session log, with where to find it.", ""]
        for dec in man["decisions"]:
            loc = located.get(dec["id"])
            where = f"[{loc[0]}, line {loc[1]}](sessions/{loc[0]}#L{loc[1]})" if loc else "(not found in the logs)"
            lines.append(f"- **{dec['id']}, {dec['when']}: {dec['what']}.** {where}")
            if dec.get("quote_from_log") and loc:
                words = re.sub(r"^\*\*His answer:\*\*\s*", "", loc[2]).strip()
                words = scrub.text(words)
                lines.append(f"  > {words[:700]}{' …' if len(words) > 700 else ''}")
    for section in man.get("sections", []):
        lines += ["", f"## {section['title']}", "", *section["lines"]]
    (out / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    counts, hits = scan(written + [out / "README.md"], private)
    (private / "scan.txt").write_text("\n".join(hits) + "\n", encoding="utf-8")
    (private / "dropped.txt").write_text("\n\n".join(scrub.dropped) + "\n", encoding="utf-8")
    print("removed:", json.dumps(scrub.counts, sort_keys=True))
    print("left for a human read (counts by pattern):", json.dumps(dict(sorted(counts.items())), sort_keys=True))
    print(f"wrote {len(written)} session files and README.md to {out}; hits listed in {private / 'scan.txt'}")


if __name__ == "__main__":
    main()
