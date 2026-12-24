"""The move guide explains the decisions file completely, and its command writes one (aud-docs-people r4 F2)."""
import contextlib
import io
import json
import re
import textwrap
from types import SimpleNamespace
from unittest import mock

from apps.accounts.models import User
from apps.tenant_migration.models import ImportIdentityDecision
from apps.tenant_migration.serializers import ImportIdentityDecisionSerializer
from tests.docs.test_people_docs import read, section

PAGE, HEADING = "docs/how-to/move-a-space.md", "Someone already has an account on the new server"


def block(language):
    return textwrap.dedent(re.search(rf"^ *```{language}\n(.*?)^ *```", section(PAGE, HEADING), re.M | re.S)[1])


def written_file():
    """What the command of the page prints, with one of three people already known here."""
    code = re.search(r"shell -v 0 -c '\n(.*?)\n' > decisions\.json", block("bash"), re.S)[1]
    people = [SimpleNamespace(source_user_id="12", source_email=None),
              SimpleNamespace(source_user_id="15", source_email="Ada@Example.org"),
              SimpleNamespace(source_user_id="31", source_email="new@example.org")]
    here = [SimpleNamespace(pk=4, email="ada@example.org", username="ada")]
    accounts, decisions = mock.Mock(), mock.Mock()
    accounts.filter.return_value.exclude.return_value = here
    decisions.filter.return_value.order_by.return_value = people
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(User, "objects", accounts), mock.patch.object(ImportIdentityDecision, "objects", decisions), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        exec(code, {})
    assert err.getvalue() == "Link ada@example.org to the account ada (number 4)\n"
    return json.loads(out.getvalue())


def test_the_command_writes_the_example():
    assert written_file() == json.loads(block("json"))


def test_the_import_accepts_every_row_and_the_page_explains_every_field():
    for row in json.loads(block("json")):
        check = ImportIdentityDecisionSerializer(data=row)
        assert check.is_valid(), check.errors
    for field in ImportIdentityDecisionSerializer().fields:
        assert f"| `{field}` |" in section(PAGE, HEADING), field


def test_the_refusal_leads_to_the_file():
    refusal = "A created person's email already belongs to a target person"
    assert refusal in read("backend/apps/tenant_migration/portable_people.py")
    row = next(line for line in read(PAGE).splitlines() if line.startswith(f"   | `{refusal}`"))
    anchor = "#someone-already-has-an-account-on-the-new-server"
    assert anchor in row and f"move-a-space.md{anchor}" in read("docs/self-hosting.md")
    assert "Import the space before you invite people there" in section(PAGE, "Before you start")
