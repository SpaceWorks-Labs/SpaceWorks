"""persona-fx-events-r4 F2: the operator audit action reference is generated, and stays in step (no database)."""

from pathlib import Path

from apps.audit.action_reference import DOCUMENT_PATH, render
from apps.audit.presentation_catalog import DENIED_ACTION_PREFIXES, PRESENTATION_CATALOG

DOCUMENT = Path(__file__).resolve().parents[2].joinpath(*DOCUMENT_PATH)


def test_the_committed_reference_is_exactly_what_the_catalogue_renders():
    assert DOCUMENT.read_bytes() == render().encode("utf-8"), "run manage.py audit_action_reference"


def test_every_catalogue_action_and_shared_prefix_has_its_line():
    document = render()
    assert "\r" not in document and document.endswith("\n")
    for action in PRESENTATION_CATALOG:
        assert f"| `{action}` |" in document
    for prefix in DENIED_ACTION_PREFIXES:
        assert f"\n- `{prefix}`\n" in document
