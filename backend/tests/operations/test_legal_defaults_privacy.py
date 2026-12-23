"""aud-privacy F6: the shipped privacy page says what the code does (no database)."""

from pathlib import Path

import pytest

from apps.operations.legal_defaults import privacy_default

ROOT = Path(__file__).resolve().parents[3]


def test_it_no_longer_promises_that_nobody_else_can_see_you():
    text = privacy_default()
    assert "Other spaces on the same installation cannot see your records" not in text
    assert "visible to signed-in people on this installation unless you turn it off" in text


@pytest.mark.parametrize("said", [
    "who is here now",                      # presence shows names
    "off until you agree to it",            # analytics, replay and error reports need consent
    "Networks are forgotten after 90 days and devices after 180 days",
    "CAPTCHA", "leaked passwords",
])
def test_it_mentions_what_it_used_to_leave_out(said):
    assert said in privacy_default()


def test_the_docs_list_what_is_collected_and_why():
    page = (ROOT / "docs" / "architecture" / "data-and-privacy.md").read_text(encoding="utf-8")
    section = page.split("## What we collect and why", 1)[1].split("\n## ", 1)[0]
    assert section.count("\n| ") >= 11
