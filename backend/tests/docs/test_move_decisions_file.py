"""The move guide explains the decisions file completely, and its steps turn the draft into its example (aud-docs-people r4 F2)."""
import json
import re
import textwrap

import pytest

from apps.tenant_migration.decisions_draft import require_complete_decisions
from apps.tenant_migration.selfhost_move_import import SelfHostImportError
from apps.tenant_migration.serializers import ImportIdentityDecisionSerializer
from tests.docs.test_people_docs import read, section

PAGE, HEADING = "docs/how-to/move-a-space.md", "Someone already has an account on the new server"
DRAFT = {"identity_resolution": "", "membership_disposition": "", "target_user_id": None, "grant_staff_roles": None}


def example():
    return json.loads(textwrap.dedent(re.search(r"^ *```json\n(.*?)^ *```", section(PAGE, HEADING), re.M | re.S)[1]))


def test_the_steps_turn_the_draft_into_the_example():
    linked, other = example()
    draft = [linked, {**other, **DRAFT}]
    with pytest.raises(SelfHostImportError, match="still needs a choice"):
        require_complete_decisions(draft)
    text = json.dumps(draft, indent=2)
    changes = re.search(r"sed -i '(.*?)' decisions\.json", section(PAGE, HEADING))[1]
    for old, new in re.findall(r"s/(.*?)/(.*?)/", changes):
        text = text.replace(old, new)
    assert json.loads(text) == example()
    require_complete_decisions(example())


def test_the_import_accepts_every_row_and_the_page_explains_every_line():
    for row in example():
        check = ImportIdentityDecisionSerializer(data={key: value for key, value in row.items() if value is not None})
        assert check.is_valid(), check.errors
        assert set(row) == {"source_user_id", "masked_email", *DRAFT}
        for line in row:
            assert f"| `{line}` |" in section(PAGE, HEADING), line


def test_the_refusal_leads_to_the_file():
    refusal = "A created person's email already belongs to a target person"
    assert refusal in read("backend/apps/tenant_migration/portable_people.py")
    row = next(line for line in read(PAGE).splitlines() if line.startswith(f"   | `{refusal}`"))
    anchor = "#someone-already-has-an-account-on-the-new-server"
    assert anchor in row and f"move-a-space.md{anchor}" in read("docs/self-hosting.md")
    assert "Import the space before you invite people there" in section(PAGE, "Before you start")
