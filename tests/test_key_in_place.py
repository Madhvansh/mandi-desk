"""Brief: 'Once the documented prerequisites and SARVAM_API_KEY are in place, one command from a fresh clone
should start the backend.' The key can be in place as a shell variable or in .env; compose must pass on both,
and an empty value must count as missing so the page says which setting to fix."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_compose_passes_the_key_from_the_shell_or_from_dotenv():
    text = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    chat = text.split("\n  chat:")[1].split("\nnetworks:")[0]
    # ${SARVAM_API_KEY:-} is filled from the shell first, then from .env beside compose.yaml
    assert re.search(r"^\s+SARVAM_API_KEY: \$\{SARVAM_API_KEY:-\}", chat, re.M)
    mcp = text.split("\n  mcp:")[1].split("\n  chat:")[0]
    assert "SARVAM_API_KEY" not in mcp and "env_file" not in mcp      # the data server never sees the key


def test_an_empty_key_counts_as_missing(monkeypatch, tmp_path):
    from mandi_desk import app
    monkeypatch.setattr(app, "ROOT", tmp_path)                        # no .env beside the code
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert app.load_key() is None
    monkeypatch.setenv("SARVAM_API_KEY", " k-123 ")
    assert app.load_key() == "k-123"
