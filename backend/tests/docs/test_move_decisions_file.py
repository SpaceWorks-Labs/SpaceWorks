"""The move guide explains the decisions file completely, and its steps turn the draft into its example (aud-docs-people r4 F2)."""
import json
import re
import textwrap

from apps.tenant_migration.decisions_check import _entry_problems, holder_text
from apps.tenant_migration.serializers import ImportIdentityDecisionSerializer
from tests.docs.test_people_docs import read, section

PAGE, HEADING = "docs/how-to/move-a-space.md", "Someone already has an account on the new server"
DRAFT = {"identity_resolution": "", "membership_disposition": "", "target_user_id": None, "grant_staff_roles": None,
         "without_address": False, "other_address": False}


def example():
    return json.loads(textwrap.dedent(re.search(r"^ *```json\n(.*?)^ *```", section(PAGE, HEADING), re.M | re.S)[1]))


def test_the_steps_turn_the_draft_into_the_example():
    linked, other = example()["people"]
    draft = {**example(), "people": [linked, {**other, **DRAFT}]}
    assert _entry_problems(draft["people"])[1][0].startswith("Entry 15: write link_existing or create_walk_in")
    text = json.dumps(draft, indent=2)
    changes = re.search(r"sed -i '(.*?)' decisions\.json", section(PAGE, HEADING))[1]
    for old, new in re.findall(r"s/(.*?)/(.*?)/", changes):
        text = text.replace(old, new)
    assert json.loads(text) == example()
    assert _entry_problems(example()["people"])[1] == []


def test_the_import_accepts_every_row_and_the_page_explains_every_line():
    assert re.fullmatch(r"[0-9a-f]{64}", example()["archive"])
    for row in example()["people"]:
        check = ImportIdentityDecisionSerializer(data={key: value for key, value in row.items() if value is not None})
        assert check.is_valid(), check.errors
        assert set(row) == {"source_user_id", "masked_email", *DRAFT}
        for line in row:
            assert f"| `{line}` |" in section(PAGE, HEADING), line


def test_the_refusals_lead_to_the_way_on():
    refusal = "here has the same address"
    assert refusal in holder_text("12", 4, True)
    assert holder_text("12", 4, True).split(". The same")[0] in section(PAGE, HEADING)
    row = next(line for line in read(PAGE).splitlines() if line.startswith(f"   | `{refusal}`"))
    anchor = "#someone-already-has-an-account-on-the-new-server"
    assert anchor in row and f"move-a-space.md{anchor}" in read("docs/self-hosting.md")
    assert "Import the space before you invite people there" in section(PAGE, "Before you start")
    copies = read("backend/apps/tenant_migration/second_copy.py")
    for words in ("This space is already on this server", "running or stopped halfway"):
        assert words in copies and f"| `{words}` |" in read(PAGE)
    assert '"without_address": true' in section(PAGE, HEADING)
