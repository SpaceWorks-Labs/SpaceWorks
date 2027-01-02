"""No decorated receipt writer can escape the admission closure."""
import pytest

from tests.events.preparation_inventory_r16 import EVENTS
from tests.events.test_authority_structure_r35_cx11a import authority_admission_failures
from tests.events.test_key_preparation_structure_r16_cx11a import _declared_capabilities

pytestmark = pytest.mark.area_events


def test_receipt_path_outside_shared_table_is_rejected():
    declared = _declared_capabilities()
    declared.pop("badge_prints.record_receipts")
    failures = authority_admission_failures(declared)
    assert any(row[0:2] == ("badge_prints.py", "record_receipts") and row[-1] == "unregistered command" for row in failures)


def test_new_decorated_receipt_writer_is_rejected():
    relative = "badge_prints.py"
    text = (EVENTS / relative).read_text(encoding="utf-8-sig")
    text += "\n@event_write(permission=False)\ndef unreviewed_receipts(event, actor=None):\n    pass\n"
    failures = authority_admission_failures(_declared_capabilities(), {relative: text})
    assert any(row[0:2] == (relative, "unreviewed_receipts") and row[-1] == "unregistered command" for row in failures)
    assert any(row[0:2] == (relative, "unreviewed_receipts") and row[-1] == "unreviewed decorated source policy" for row in failures)


@pytest.mark.parametrize("relative,original,replacement,reason", [
    ("services_preflight.py", 'if module == "badge_prints":', 'if module == "unreviewed":', "missing receipt source admission"),
    ("badge_prints.py", "        require_desk_print(event)", "        None", "incomplete receipt source policy"),
    ("badge_prints.py", "event_authority.require(fresh_actor(actor), event, permission)", "None", "incomplete receipt source policy"),
    ("badge_prints.py", "source_revalidate(event)", "None", "incomplete receipt source policy"),
])
def test_decorated_receipt_source_policy_is_inspected(relative, original, replacement, reason):
    text = (EVENTS / relative).read_text(encoding="utf-8-sig")
    # Target the policy, not require_desk_print's declaration.
    changed = text.replace(original, replacement, 1)
    assert changed != text
    failures = authority_admission_failures(_declared_capabilities(), {relative: changed})
    assert any(row[0:2] == ("badge_prints.py", "record_receipts") and row[-1] == reason for row in failures)
