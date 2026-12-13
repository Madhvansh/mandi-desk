"""The transcript scrubber removes what the brief says to remove, and nothing it should keep."""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("scrub", ROOT / "scripts" / "scrub_transcripts.py")
scrub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scrub)


def make(tmp_path, redact="", drop="", env=""):
    (tmp_path / "redact.txt").write_text(redact, encoding="utf-8")
    (tmp_path / "drop.txt").write_text(drop, encoding="utf-8")
    e = tmp_path / ".env"
    e.write_text(env, encoding="utf-8")
    return scrub.Scrubber(tmp_path, e)


def test_credentials_contacts_and_ids(tmp_path):
    s = make(tmp_path, env="SARVAM_API_KEY=abcd1234efgh5678ijkl9012mnop3456qrst\n")
    out = s.text("key abcd1234efgh5678ijkl9012mnop3456qrst; mail a.b@example.com; call +91 98765 43210; "
                 "Org ID: 7f3a9c21; sk-ABCDEF1234567890abcdef; commit noreply@anthropic.com")
    assert "abcd1234" not in out and "[SARVAM_API_KEY]" in out
    assert "a.b@example.com" not in out and "98765" not in out and "7f3a9c21" not in out and "sk-ABC" not in out
    assert "noreply@anthropic.com" in out


def test_ordinary_text_survives(tmp_path):
    s = make(tmp_path)
    t = ("Plan total ₹3,50,964 from line 26148 of data/prices.csv; read 03_UNTAPPED_AREAS_AND_SITUATIONAL.md and "
         "session 01-claude-main-architecture-build.md; your Org ID numbers stay private; uuid "
         "d6940431-3ae4-42cb-8270-a4a54efce8fe")
    assert s.text(t) == t


def test_private_strings_and_sentences(tmp_path):
    s = make(tmp_path, redact="Some Relative\nacme corp => [another take-home]\n", drop=r"\bacme\b" + "\n")
    out = s.text("Account of Some Relative. Read the Acme Corp prompts for style.")
    assert "Some Relative" not in out and "[another take-home]" in out
    s = make(tmp_path, drop=r"\bacme\b" + "\n")
    out = s.text("- The plan is ours. That is where Acme went wrong. Keep the track record.")
    assert out.startswith("- The plan is ours.") and "Acme" not in out and "Keep the track record." in out
    assert s.text("Acme story, part 1. Acme story, part 2.") == "_[removed: an unrelated personal matter]_"


def test_paste_is_marked_and_paths_outside_are_hidden():
    out = scrub.paste_marked('before <pasted_content id="e11f">\nreview text\n</pasted_content id="e11f"> after')
    assert "**[Pasted in by him]**" in out and "> review text" in out and "pasted_content" not in out
    assert scrub.short_path("C:/Users/x/.claude/projects/p/memory/a.md") == "[a file outside this project]"
    assert scrub.short_path("C:/Users/x/Downloads/Other/notes.txt") == "[a file outside this project]"
    assert scrub.short_path("C:/Users/x/work/Sarvam/sde/mandi-desk/src/x.py") == "mandi-desk/src/x.py"
    assert scrub.one_line("Bash", {"command": "cat ~/.claude/history.jsonl"}).startswith("ran a command on local agent")


def test_local_folders_become_home_relative(tmp_path):
    sc = make(tmp_path)
    out = sc.text('cd "/c/Users/someone/Downloads/DSA TRACKER/Sarvam/sde/mandi-desk" && type C:\\Users\\someone\\x.txt')
    assert out == 'cd "~/Sarvam/sde/mandi-desk" && type ~\\x.txt' and sc.counts["local path"] == 2


def test_a_message_typed_while_the_model_works_is_kept(tmp_path):
    import json
    log = tmp_path / "s.jsonl"
    rows = [{"type": "attachment", "timestamp": "2026-12-13T09:24:59Z",
             "attachment": {"type": "queued_command", "prompt": "pause the lanes for now", "origin": {"kind": "human"}}},
            {"type": "attachment", "timestamp": "2026-12-13T09:25:00Z",
             "attachment": {"type": "queued_command", "prompt": "<task-notification>done</task-notification>",
                            "origin": {"kind": "task"}}},
            {"type": "attachment", "timestamp": "2026-12-13T09:25:01Z",
             "attachment": {"type": "queued_command", "origin": {"kind": "human"},
                            "prompt": [{"type": "text", "text": "restart them [Image #1]"}, {"type": "image", "source": {}}]}}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    events = list(scrub.read_claude(str(log)))
    assert [(who, text) for _, who, text in events] == [("user", "pause the lanes for now"),
                                                         ("user", "restart them [image removed]\n\n[1 image removed]")]


def test_a_named_persons_background_goes_whole_and_the_mail_facts_stay(tmp_path):
    (tmp_path / "people.txt").write_text("name \\bAsha\\b\ncue \\bex-[a-z]\ncue \\blinkedin\\b\ncue ^\\s*(-\\s+)?web search:\n"
                                         "keep \\bcc'd\\b\n", encoding="utf-8")
    s = make(tmp_path)
    out = s.text("- Asha (ex-Acme) will like tests.\nThe mail cc'd Asha.\n- web search: Asha linkedin\n"
                 "- `$ grep -i asha notes.md`\nThe product ships voice models.")
    lines = out.split("\n")
    assert lines[0] == "- " + scrub.PERSON and lines[2] == "- " + scrub.PERSON
    assert lines[1] == "The mail cc'd Asha." and lines[3].startswith("- `$ grep") and lines[4].startswith("The product")
