"""R25-4 source probes: registry fields and explicit DOB/key roots stay visible."""
import ast

import pytest

from tests.events.admission_policies_r37_cx11a import private_read_failures
from tests.events.preparation_inventory_r16 import EVENTS, PRIVATE_FIELDS, PRIVATE_ROOTS, inventory

pytestmark = pytest.mark.area_events


@pytest.mark.parametrize("expression", [
    "registration.custom_answers", "application.answers_snapshot", "role.answers",
    "decrypt_source(registration)", "get_dek(target.makerspace_id, 1)",
    "decrypt_with_key_loader(registration.custom_answers)", "prepared_key(target.makerspace_id)",
    "unwrap_dek(key)",
])
def test_metadata_preflight_rejects_every_registered_answer_or_explicit_crypto_read(expression):
    relative = "services_preflight.py"
    original = (EVENTS / relative).read_text(encoding="utf-8-sig")
    changed = original.replace('    module = function.__module__.removeprefix("apps.events.")',
        '    ' + expression + '\n    module = function.__module__.removeprefix("apps.events.")', 1)
    assert changed != original
    ast.parse(changed)
    failures = private_read_failures({relative: changed})
    assert any(row[:2] == (relative, "preflight") and row[-1] == "private read before complete admission"
               for row in failures)


def test_role_answers_moved_before_shared_admission_are_rejected():
    relative = "contributions/role_workflow.py"
    original = (EVENTS / relative).read_text(encoding="utf-8-sig")
    anchor = '    ports().require_role_audience(actor_id=actor.pk, event_id=event_id, posting_id=row.posting_id)'
    changed = original.replace(anchor, '    row.answers\n' + anchor, 1)
    assert changed != original
    ast.parse(changed)
    assert (relative, "edit", "private read before complete admission") in private_read_failures({relative: changed})


@pytest.mark.parametrize("view,field", [("TicketClaimView", "attendee_email"), ("TicketTransferAcceptView", "to_email")])
def test_preview_recipient_read_moved_before_context_is_rejected(view, field):
    relative = "views_ticketing_claims.py"
    original = (EVENTS / relative).read_text(encoding="utf-8-sig")
    tree = ast.parse(original)
    klass = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == view)
    handler = next(node for node in klass.body if isinstance(node, ast.FunctionDef) and node.name == "get")
    lines = original.splitlines()
    owner = "seat" if field == "attendee_email" else "transfer"
    boundary = next(node for node in handler.body if isinstance(node, ast.With))
    lines.insert(boundary.lineno - 1, "        " + owner + "." + field)
    changed = "\n".join(lines)
    ast.parse(changed)
    assert (relative, view, "private preview read outside admission") in private_read_failures({relative: changed})


@pytest.mark.parametrize("name,delegate", [("assign_attendees", "_assign_attendees"), ("chase", "_chase")])
def test_attendee_delegate_outside_its_boundary_is_rejected(name, delegate):
    relative = "orders_attendees.py"
    original = (EVENTS / relative).read_text(encoding="utf-8-sig")
    tree = ast.parse(original)
    node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    body = next(child for child in node.body if isinstance(child, ast.With))
    lines = original.splitlines()
    lines[body.lineno - 1:body.end_lineno] = [
        "    return " + delegate + "(order, member=member" + (", assignments=assignments)" if name == "assign_attendees" else ")")]
    changed = "\n".join(lines)
    ast.parse(changed)
    assert (relative, name, "attendee command outside admission") in private_read_failures({relative: changed})


def test_registry_inventory_includes_mapped_answers_dynamic_reads_and_explicit_key_engines():
    assert {"custom_answers", "answers_snapshot", "answers", "source_dob_envelope"} <= PRIVATE_FIELDS
    assert {"apps.encryption.crypto.decrypt_with_key_loader", "apps.encryption.services.get_dek",
            "apps.encryption.services.unwrap_dek", "apps.events.answer_derivations.crypto.prepared_key"} <= PRIVATE_ROOTS
    relative = "services_preflight.py"
    text = (EVENTS / relative).read_text(encoding="utf-8-sig")
    changed = text + '\n\ndef unreviewed_private_entry(row, field_name):\n    return getattr(row, field_name)\n'
    discovered = inventory({relative: changed}, complete=True)
    assert discovered["services_preflight.unreviewed_private_entry"] == (
        "apps.encryption.mappers.ScopedPiiModelMixin.__getattribute__",)
