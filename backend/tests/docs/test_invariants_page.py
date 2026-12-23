"""docs/INVARIANTS.md: every section is findable and no link leads to a private file (aud-docs-dev F7)."""
import re
from pathlib import Path

TEXT = (Path(__file__).resolve().parents[3] / "docs/INVARIANTS.md").read_text(encoding="utf-8")


def test_invariants_contents_lists_every_section():
    head, body = TEXT.split("## Contents\n", 1)
    contents = body.split("\n## ", 1)[0]
    sections = re.findall(r"^## (.+)$", re.sub(r"```.*?```", "", "## " + body.split("\n## ", 1)[1], flags=re.S), re.M)
    links = dict(re.findall(r"^- \[(.+)\]\(#([^)]+)\)$", contents, re.M))
    assert list(links) == [s.replace("[", "(").replace("]", ")") for s in sections]


def test_no_reader_is_sent_to_private_files():
    assert re.findall(r"\b(?:qrun4?|testlock)\.sh\b|handover/(?:reports|queue|testlogs)\S*", TEXT) == []
