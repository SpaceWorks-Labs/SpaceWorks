"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states of the staff join-request lifecycle routes.

Each route is driven over HTTP with the request in a live state (the edit is allowed) and in a closed one (the edit is
refused with the exact code), so the matrix cells cite real, exact assertions.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import MembershipRequest
from tests.makerspaces.l4_helpers import features_off, features_on
from tests.makerspaces.test_membership_admission_matrix import _application
from tests.makerspaces.test_membership_matrix_actors import _client

pytestmark = pytest.mark.django_db(transaction=True)


_COUNTER = [0]


def _open(*features):
    """A fresh approval-mode space (unique slug and people per call) with one open request."""
    from decimal import Decimal

    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.makerspaces.models import MembershipPlan
    from tests.makerspaces.test_membership_j1 import manager, space as make_space, user

    _COUNTER[0] += 1
    slug = f"gmem3-lc-{_COUNTER[0]}"
    makerspace = make_space(slug)
    makerspace.enabled_modules = sorted(set(makerspace.enabled_modules or []) | {"membership"})
    makerspace.save(update_fields=["enabled_modules"])
    actor = manager(makerspace, f"{slug}-mgr")
    plan = MembershipPlan.objects.create(makerspace=makerspace, name="Plan", interval="monthly", amount=Decimal("0.00"), currency="usd")
    update_settings(actor, makerspace, {"join_mode": "approval", "payment_timing": "after_activation", "default_plan": plan})
    makerspace.refresh_from_db()
    features_on(makerspace, *features)
    return makerspace, actor, _application(makerspace, user(f"{slug}-applicant"))


def _post(actor, name, args, body=None):
    return _client(actor).post(reverse(name, args=args), body or {}, format="json")


def test_hold_parks_a_pending_request_and_refuses_one_that_is_already_closed_or_held():
    space, actor, row = _open("hold_requests")
    url = ("admin-membership-request-hold", [space.pk, row.pk])
    ok = _post(actor, url[0], url[1], {"note": "Waiting for the safety talk"})
    assert ok.status_code == 200
    row.refresh_from_db()
    assert (row.state, row.held_from_state, row.hold_note) == ("held", "requested", "Waiting for the safety talk")
    assert AuditLog.objects.filter(action="membership.request_held", makerspace=space).count() == 1
    again = _post(actor, url[0], url[1], {"note": "twice"})  # held is not a holdable state
    assert (again.status_code, again.data["code"]) == (400, "membership_hold_not_allowed")
    row.state = "revoked"
    row.save(update_fields=["state"])
    closed = _post(actor, url[0], url[1], {"note": "after decline"})
    assert (closed.status_code, closed.data["code"]) == (400, "membership_hold_not_allowed")
    assert AuditLog.objects.filter(action="membership.request_held", makerspace=space).count() == 1


def test_hold_is_a_404_while_its_switch_is_off_and_unhold_still_works():
    space, actor, row = _open("hold_requests")
    assert _post(actor, "admin-membership-request-hold", [space.pk, row.pk], {"note": "pause"}).status_code == 200
    features_off(space, "hold_requests")
    refused = _post(actor, "admin-membership-request-hold", [space.pk, row.pk], {"note": "again"})
    assert refused.status_code == 404
    resumed = _post(actor, "admin-membership-request-unhold", [space.pk, row.pk])
    assert resumed.status_code == 200  # switching Hold off never strands a held request
    row.refresh_from_db()
    assert (row.state, row.held_from_state, row.hold_note) == ("requested", "", "")


def test_unhold_restores_the_previous_state_once_and_refuses_a_request_that_is_not_held():
    space, actor, row = _open("hold_requests")
    not_held = _post(actor, "admin-membership-request-unhold", [space.pk, row.pk])
    assert (not_held.status_code, not_held.data["code"]) == (400, "membership_not_held")
    _post(actor, "admin-membership-request-hold", [space.pk, row.pk], {"note": "pause"})
    ok = _post(actor, "admin-membership-request-unhold", [space.pk, row.pk])
    assert ok.status_code == 200
    row.refresh_from_db()
    assert row.state == "requested"
    second = _post(actor, "admin-membership-request-unhold", [space.pk, row.pk])
    assert (second.status_code, second.data["code"]) == (400, "membership_not_held")
    assert AuditLog.objects.filter(action="membership.request_unheld", makerspace=space).count() == 1


def test_request_changes_sends_a_pending_request_back_and_refuses_a_closed_one():
    space, actor, row = _open("ask_changes")
    url = ("admin-membership-request-changes", [space.pk, row.pk])
    ok = _post(actor, url[0], url[1], {"reason": "Explain your skills"})
    assert ok.status_code == 200
    row.refresh_from_db()
    assert (row.state, row.changes_rounds, row.changes_note) == ("changes_requested", 1, "Explain your skills")
    waiting = _post(actor, url[0], url[1], {"reason": "again"})  # waiting for the applicant is not askable
    assert (waiting.status_code, waiting.data["code"]) == (400, "membership_changes_not_allowed")
    row.state = "revoked"
    row.save(update_fields=["state"])
    closed = _post(actor, url[0], url[1], {"reason": "after decline"})
    assert (closed.status_code, closed.data["code"]) == (400, "membership_changes_not_allowed")
    assert AuditLog.objects.filter(action="membership.changes_requested", makerspace=space).count() == 1


def test_revoking_a_request_declines_it_and_a_second_revoke_is_an_idempotent_200_with_one_audit_row():
    space, actor, row = _open()
    url = reverse("admin-membership-request-revoke", args=[row.pk])
    first = _client(actor).post(url, {"reason": "Full"}, format="json")
    assert first.status_code == 200
    row.refresh_from_db()
    stamp = row.decided_at
    assert (row.state, row.decision_note) == ("revoked", "Full")
    second = _client(actor).post(url, {"reason": "Changed my mind"}, format="json")
    assert second.status_code == 200
    row.refresh_from_db()
    assert (row.state, row.decision_note, row.decided_at) == ("revoked", "Full", stamp)
    assert MembershipRequest.objects.filter(pk=row.pk, state="revoked").count() == 1


def test_bulk_decide_refuses_an_already_decided_row_and_leaves_it_unchanged():
    space, actor, row = _open("admission_tools")
    url = reverse("admin-membership-join-requests-bulk-decide", args=[space.pk])
    first = _client(actor).post(url, {"request_ids": [row.pk], "decision": "reject", "reason": "Full"}, format="json")
    assert first.status_code == 200 and first.json()[0]["ok"] is True
    again = _client(actor).post(url, {"request_ids": [row.pk], "decision": "approve"}, format="json")
    assert again.status_code == 200  # one refusal never blocks the batch: the row answers, the call does not fail
    outcome = again.json()[0]
    assert outcome["ok"] is False
    row.refresh_from_db()
    assert row.state == "revoked"


def test_a_plain_member_is_refused_on_a_real_request_and_nothing_changes():
    """Roles cell on a REAL object id (the sweep's fake-id probe is a 404 that proves no role rule)."""
    space, actor, row = _open("hold_requests", "ask_changes", "admission_tools")
    from tests.makerspaces.l4_helpers import member
    plain = member("gmem3-lc-plain", space).user
    probes = [("admin-membership-request-hold", [space.pk, row.pk], {"note": "x"}),
              ("admin-membership-request-changes", [space.pk, row.pk], {"reason": "x"}),
              ("admin-membership-request-unhold", [space.pk, row.pk], {}),
              ("admin-membership-request-revoke", [row.pk], {"reason": "x"}),
              ("admin-membership-join-requests-bulk-decide", [space.pk], {"request_ids": [row.pk], "decision": "reject", "reason": "x"})]
    before = AuditLog.objects.filter(makerspace=space).count()
    for name, args, body in probes:
        response = _client(plain).post(reverse(name, args=args), body, format="json")
        assert (response.status_code, response.data["code"]) == (403, "permission_denied"), name
    row.refresh_from_db()
    assert row.state == "requested"
    assert AuditLog.objects.filter(makerspace=space).count() == before


def test_a_request_of_another_space_answers_exactly_like_a_missing_one_on_every_lifecycle_route():
    space, actor, _row = _open("hold_requests", "ask_changes", "admission_tools")
    _other, _other_actor, theirs = _open("hold_requests", "ask_changes", "admission_tools")
    calls = [("admin-membership-request-hold", lambda pk: [space.pk, pk], {"note": "x"}),
             ("admin-membership-request-unhold", lambda pk: [space.pk, pk], {}),
             ("admin-membership-request-changes", lambda pk: [space.pk, pk], {"reason": "x"}),
             ("admin-membership-request-revoke", lambda pk: [pk], {"reason": "x"})]
    for name, args, body in calls:
        missing = _client(actor).post(reverse(name, args=args(999999)), body, format="json")
        foreign = _client(actor).post(reverse(name, args=args(theirs.pk)), body, format="json")
        assert missing.status_code == foreign.status_code == 404, name
        assert missing.data == foreign.data, name
    theirs.refresh_from_db()
    assert theirs.state == "requested"
