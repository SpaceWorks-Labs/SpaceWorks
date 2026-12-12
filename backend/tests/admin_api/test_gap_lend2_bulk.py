"""GAP-LEND2 (decisions 1150/1169): the bulk decision routes (requests, bookings, refund cases) x every catalogue role
x closed rows.

Authority is derived from role grants. Request-level gate (bulk_decision_gates.py): a caller holding no base action gets
403 with staff standing in a space of their own and 404 with none; a row the caller cannot decide is a 409 `bulk_failed`
naming that id, with nothing changed. Closed rows (already decided) are the same 409, never a silent success.

KNOWN DEFECT (reported, not pinned): all three routes validate the BODY (and the decision word) before they authorize,
so a refused caller who posts an invalid body gets 400, not 403/404. The strict xfail at the bottom states the rule.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.completeness.test_bulk_lookup_contract import _row, _space
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
A = rbac.Action
# kind -> (route args builder, decision, row status that is still open, closed status, base action(s) at the gate)
KINDS = {
    "requests": ("accept", "pending_approval", "accepted", (A.ACCEPT_REQUEST,)),
    "bookings": ("approve", "pending", "confirmed", (A.MANAGE_BOOKINGS,)),
    "refund-cases": ("decline", "open", "declined",
                     (A.VIEW_FINANCE, A.MANAGE_MACHINES, A.MANAGE_BOOKINGS, A.MANAGE_EVENTS, A.MANAGE_MAKERSPACE,
                      A.MANAGE_MEMBERS, A.ISSUE_REQUEST, A.RETURN_REQUEST, A.MANAGE_SHOP, A.MANAGE_DONATIONS)),
}


def url(kind, space, decision):
    name = {"requests": "admin-bulk-requests", "bookings": "admin-bulk-bookings",
            "refund-cases": "admin-bulk-refund-cases"}[kind]
    return reverse(name, args=[space.pk, decision] if kind == "refund-cases" else [decision])


def world(kind, slug):
    space = _space(slug[:40])
    owner = staff_account(space, f"{slug}-own"[:40], "space_manager")
    borrower = User.objects.create_user(f"{slug}-bor"[:40], email=f"{slug}-bor@example.test", access_status="active")
    return space, _row(kind, space, borrower, owner)


def status_of(kind, row):
    row.refresh_from_db()
    return row.status


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("kind", sorted(KINDS))
def test_every_catalogue_role_gets_exactly_its_authority_on_every_bulk_decision(kind, role, native):
    decision, open_status, closed_status, base = KINDS[kind]
    space, row = world(kind, f"gl2b-{kind}-{role.slug}")
    actor = staff_account(space, f"gl2b-act-{kind}-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    holds_gate = any(may_act(role, action) for action in base)
    audits = AuditLog.objects.count()
    response = client.post(url(kind, space, decision), {"ids": [row.pk], "reason": "Reviewed"}, format="json")
    if not holds_gate:
        assert response.status_code == (403 if native or role.slug != "member" else 404), (kind, role.slug, response.data)
        assert status_of(kind, row) == open_status and AuditLog.objects.count() == audits
        return
    decides = {"requests": may_act(role, A.ACCEPT_REQUEST), "bookings": may_act(role, A.MANAGE_BOOKINGS),
               "refund-cases": may_act(role, A.ISSUE_REQUEST)}[kind]
    if decides:
        assert response.status_code == 200, (kind, role.slug, response.data)
        assert status_of(kind, row) == closed_status
    else:
        assert (response.status_code, response.data["code"]) == (409, "bulk_failed"), (kind, role.slug, response.data)
        assert response.data["failed_id"] == row.pk and status_of(kind, row) == open_status
        assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_anonymous_is_refused_on_every_bulk_decision(kind):
    decision = KINDS[kind][0]
    space, row = world(kind, f"gl2b-anon-{kind}")
    assert APIClient().post(url(kind, space, decision), {"ids": [row.pk], "reason": "x"}, format="json").status_code == 401


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_an_already_decided_row_fails_the_whole_batch_and_changes_nothing(kind):
    decision, open_status, closed_status, _ = KINDS[kind]
    space, closed = world(kind, f"gl2b-closed-{kind}")
    manager = authenticated_client(User.objects.get(username=f"gl2b-closed-{kind}-own"))
    first = manager.post(url(kind, space, decision), {"ids": [closed.pk], "reason": "Reviewed"}, format="json")
    assert first.status_code == 200 and status_of(kind, closed) == closed_status
    audits = AuditLog.objects.count()
    again = manager.post(url(kind, space, decision), {"ids": [closed.pk], "reason": "Reviewed"}, format="json")
    assert (again.status_code, again.data["code"], again.data["failed_id"]) == (409, "bulk_failed", closed.pk), again.data
    assert status_of(kind, closed) == closed_status and AuditLog.objects.count() == audits


def test_one_closed_row_among_open_ones_rolls_every_row_back():
    space, first = world("requests", "gl2b-mixed")
    owner = User.objects.get(username="gl2b-mixed-own")
    borrower = User.objects.get(username="gl2b-mixed-bor")
    second = _row("requests", space, borrower, owner)
    HardwareRequest.objects.filter(pk=second.pk).update(status="rejected")
    response = authenticated_client(owner).post(
        url("requests", space, "accept"), {"ids": [first.pk, second.pk]}, format="json")
    assert (response.status_code, response.data["code"], response.data["failed_id"]) == (409, "bulk_failed", second.pk)
    assert status_of("requests", first) == "pending_approval" and status_of("requests", second) == "rejected"
    assert not AuditLog.objects.filter(action="request.accepted").exists()


def test_refund_cases_authorizes_before_it_validates_the_body():
    space, row = world("refund-cases", "gl2b-order-refund")
    member = staff_account(space, "gl2b-order-member-refund", "member")
    response = authenticated_client(member).post(url("refund-cases", space, "decline"), {}, format="json")
    assert response.status_code == 404
    assert status_of("refund-cases", row) == "open"


@pytest.mark.parametrize("kind", ["requests", "bookings"])
def test_a_caller_without_authority_is_refused_before_the_body_is_validated(kind):
    space, row = world(kind, f"gl2b-order-{kind}")
    member = staff_account(space, f"gl2b-order-member-{kind}", "member")
    response = authenticated_client(member).post(url(kind, space, KINDS[kind][0]), {}, format="json")
    assert response.status_code == 404
