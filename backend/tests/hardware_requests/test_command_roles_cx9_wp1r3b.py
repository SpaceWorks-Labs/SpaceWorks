"""Resolved staff workflow commands x all fixed roles and Handover combinations."""
import ast
import inspect

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.hardware_requests import urls
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.hardware_requests.test_state_census_cx9_wp1r3b import prepare
from tests.modules.switch_matrix_helpers import _methods
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import return_payload

pytestmark = [pytest.mark.django_db, pytest.mark.area_request_workflow,
              pytest.mark.area_lending, pytest.mark.area_guest_handover]
# Expected authority comes from the decided role matrix, independently of rbac.can.
HANDOVER = {"space_manager", "inventory_manager", "handover"}
REVIEW = {"space_manager", "inventory_manager"}
CASES = {
    "request-accept": ("pending_approval", "accepted", REVIEW, ["request.accepted"]),
    "request-reject": ("pending_approval", "rejected", REVIEW, ["request.rejected"]),
    "request-assign-box": ("accepted", "accepted", HANDOVER, ["box.assigned", "box.scanned"]),
    "request-issue": ("accepted", "issued", HANDOVER, ["evidence.attached", "request.issued"]),
    "request-return-due": ("issued", "issued", REVIEW, ["request.return_due_updated"]),
    "request-return": ("issued", "returned", HANDOVER, ["request.returned", "evidence.attached", "box.scanned"]),
    "guest-admin-request-return": ("issued", "returned", HANDOVER, ["request.returned", "evidence.attached", "box.scanned"]),
    "request-declare-lost": ("issued", "closed_with_issue", HANDOVER, ["item.missing", "request.closed_with_issue"]),
    "staff-request-cancel": ("accepted", "cancelled", REVIEW, ["request.cancelled"]),
    "staff-loan-renew": ("issued", "issued", REVIEW, ["request.renewed"]),
}


def commands():
    found = []
    for entry in urls.urlpatterns:
        if not str(entry.pattern).startswith(("admin/", "guest-admin/")):
            continue
        cls = entry.callback.cls
        if "POST" not in _methods(entry.callback):
            continue
        function = cls.post
        tree = ast.parse(inspect.cleandoc(inspect.getsource(function)))
        if any(isinstance(node, ast.Call) and ast.unparse(node.func).startswith("workflow.")
               for node in ast.walk(tree)):
            found.append(entry.name)
    return tuple(sorted(found))


COMMANDS = commands()
ROLE_SETS = [(role.slug,) for role in ROLE_CATALOG] + [
    ("handover", "inventory_manager"), ("handover", "event_manager")]


def test_every_resolved_staff_workflow_command_has_a_case():
    assert set(COMMANDS) == set(CASES)
    assert len(COMMANDS) == len(CASES)


def payload(name, row, issue, returned, now):
    if name.endswith("return"):
        return return_payload(row, returned)
    if name == "request-assign-box":
        return {"box_code": row.assigned_box.code}
    if name == "request-issue":
        return {"evidence_id": issue.pk, "remark": "Counted — أدوات 🔧"}
    if name == "request-return-due":
        return {"return_due_at": now.isoformat()}
    if name == "request-declare-lost":
        return {"reason": "not_returned", "remark": "Three calls — أدوات 🔧"}
    return {"reason": "Unavailable — أدوات 🔧"} if name in {"request-reject", "staff-request-cancel"} else {}


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("roles", ROLE_SETS, ids=lambda roles: "+".join(roles))
@pytest.mark.parametrize("name", COMMANDS)
def test_every_staff_command_enforces_exact_role_union_and_audit(native, roles, name, monkeypatch):
    state, destination, allowed, actions = CASES[name]
    space, _, product, row, issue, returned, now = prepare(native, state, monkeypatch)
    actor = staff_account(space, "r3b-command-actor", *roles)
    client = role_client(actor, space, native, roles == ("member",))
    args = [space.pk, row.pk] if name in {"staff-request-cancel", "staff-loan-renew"} else [row.pk]
    before, audits = snapshot(), AuditLog.objects.count()
    response = send(client, "POST", reverse("hardware_requests:" + name, args=args),
                    payload(name, row, issue, returned, now))
    if not set(roles) & allowed:
        # Decision 593 conceals these requests from browser members. Native member grants stop at authentication.
        concealed = not native and roles == ("member",) and name in {
            "request-assign-box", "request-issue", "request-return-due", "request-return",
            "guest-admin-request-return", "staff-loan-renew", "request-declare-lost",
        }
        assert response_pair(response) == ((404, "not_found") if concealed else (403, "permission_denied"))
        assert snapshot() == before
        return
    assert response_pair(response) == (200, None)
    row.refresh_from_db()
    product.refresh_from_db()
    assert row.status == destination
    recorded = list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:])
    # Notification intents are an additive, separately-asserted outbox side effect (hardware.request source).
    assert [a for a in recorded if a != "notification.intent_created"] == actions
    expected = ((8, 2, 0) if name in {"request-accept", "request-assign-box"}
                else (10, 0, 0) if name.endswith("return") or name in {"request-reject", "staff-request-cancel"}
                else (8, 0, 0) if name == "request-declare-lost"
                else (8, 0, 2))
    assert (product.available_quantity, product.reserved_quantity, product.issued_quantity) == expected
    if name == "request-declare-lost":
        assert product.lost_quantity == 2
    if name == "staff-loan-renew":
        assert row.renewal_count == 1
    if name == "request-issue":
        assert (row.issue_evidence_id, row.issue_remark) == (issue.pk, "Counted — أدوات 🔧")


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("principal", ["foreign", "restricted", "suspended"])
@pytest.mark.parametrize("disabled", [False, True])
@pytest.mark.parametrize("name", COMMANDS)
def test_every_staff_command_checks_tenant_and_active_status_before_switches(
        native, principal, disabled, name, monkeypatch):
    from tests.modules.switch_matrix_helpers import live_space, MODULE_KEYS
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    state = CASES[name][0]
    space, _, _, row, issue, returned, now = prepare(native, state, monkeypatch)
    actor_space = live_space("r3b-command-foreign", MODULE_KEYS) if principal == "foreign" else space
    actor = staff_account(actor_space, "r3b-command-standing", "space_manager")
    client = role_client(actor, actor_space, native)
    if principal != "foreign":
        actor.access_status = principal
        actor.save(update_fields=["access_status"])
    if disabled:
        switch(space, "guest_handover" if name.startswith("guest-admin") else "request_workflow")
    args = [space.pk, row.pk] if name in {"staff-request-cancel", "staff-loan-renew"} else [row.pk]
    before = snapshot()
    response = send(client, "POST", reverse("hardware_requests:" + name, args=args),
                    payload(name, row, issue, returned, now))
    expected = ((403, "permission_denied") if native else (404, "not_found")) if principal == "foreign" else (
        (401, "account_" + principal) if native else (403, "permission_denied"))
    assert response_pair(response) == expected
    assert snapshot() == before
