"""Step 6b: the demo page shows real screenshots with honest captions."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "docs" / "demo.md"
BANNED = "prod" + "uction"


def text():
    return DEMO.read_text(encoding="utf-8")


def test_demo_page_exists_and_links_six_existing_screenshots():
    imgs = re.findall(r"!\[[^\]]*\]\((screenshots/[^)]+\.png)\)", text())
    assert len(imgs) == 6
    for rel in imgs:
        assert (ROOT / "docs" / rel).is_file(), rel


def test_every_image_has_a_long_alt_text_and_a_caption():
    for alt in re.findall(r"!\[([^\]]*)\]\(", text()):
        assert len(alt) >= 20
    assert text().count("**What to notice:**") == 6


def test_demo_states_how_the_runs_were_made():
    t = text().lower()
    for must in ("synthetic data", "11 dec 2026", "gemini-3.5-flash-lite", "one live run each"):
        assert must in t, must


def test_demo_has_no_dashes_banned_word_or_web_addresses():
    t = text()
    assert "\u2014" not in t and "\u2013" not in t
    assert BANNED not in t.lower()
    assert "http://" not in t and "https://" not in t


def test_readme_links_to_the_demo_page():
    assert "docs/demo.md" in (ROOT / "README.md").read_text(encoding="utf-8")
