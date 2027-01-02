"""MONEY-EVT-A closed states: each closer drives one route's object past the point the route may act on it.

A closer takes the world ``build`` returned (its first call may be a real HTTP success, which is the live control)
and returns ``(client, url, body, expected)`` for the call that must now be refused. State is prepared through the
real workflow services, never by writing a status column, except where the state is a registration's own status.
"""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.event_reimbursements import award_workflow, claim_workflow
from apps.event_reimbursements.models import GrantAward
from apps.events.models import EventRegistration
from tests.event_reimbursements.conftest import cmd
from tests.event_reimbursements.helpers import decision_data
from tests.event_reimbursements.mea_support import accepted, build, fresh, wire
from tests.modules.switch_matrix_object_helpers import client_for

ADMIN = "admin-event-reimbursement-"
MEMBER = "member-event-reimbursement-"


def _claim_world(make_world, monkeypatch):
    """A submitted claim (state ``submitted``) with its attached receipt: the world of ``claim-review``."""
    w, space, client, objects, url, body = build(ADMIN + "claim-review", "POST", make_world, monkeypatch)
    return w, space, client, objects, objects["claim"], url, body


def attendance_attest(w, space, client, objects, url, body):
    EventRegistration.objects.filter(pk=body["registration_id"]).update(status="cancelled")
    return client, url, body, (400, "invalid_attendance_attestation")


def claim_correct_decision(make_world, monkeypatch):
    w, space, client, objects, claim, _url, _body = _claim_world(make_world, monkeypatch)
    line_id = claim.current_revision.lines.get().line_uuid
    body = decision_data(w, claim, line_id, 5000, outcome="partially_approved")
    body.pop("mode")
    url = reverse(ADMIN + "claim-correct-decision", kwargs={"pk": w.event.pk, "claim_id": claim.pk})
    return client, url, wire(body), (409, "claim_not_reviewable")


def claim_extend(make_world, monkeypatch):
    w, space, client, objects, claim, _url, _body = _claim_world(make_world, monkeypatch)
    url = reverse(ADMIN + "claim-extend", kwargs={"pk": w.event.pk, "claim_id": claim.pk})
    body = wire(cmd(claim.version, due_revision=claim.due_revision, due_at=timezone.now() + timedelta(days=30),
        reason_code="deadline_extension", note="Travel evidence delayed"))
    return client, url, body, (409, "claim_closed")


def claim_review(make_world, monkeypatch):
    w, space, client, objects, claim, url, body = _claim_world(make_world, monkeypatch)
    accepted(client, url, body, 200)  # the home control: finance approves the submitted claim over HTTP
    line_id = claim.current_revision.lines.get().line_uuid
    return client, url, wire(decision_data(w, claim, line_id, 10000)), (409, "claim_not_reviewable")


def crew_pool(w, space, client, objects, url, body):
    accepted(client, url, body, 201)
    return client, url, wire(cmd(initial_total_minor=50000)), (409, "crew_pool_exists")


def direct_booking(w, space, client, objects, url, body):
    accepted(client, url, body, 200)
    grant, pool = objects["grant"], objects["pool"]
    grant.refresh_from_db(); pool.refresh_from_db()
    return client, url, fresh(body, grant.version, expected_pool_version=pool.version, reference="MEA-2"), (
        409, "accepted_award_immutable")


def direct_booking_cancel(w, space, client, objects, url, body):
    accepted(client, url, body, 200)
    grant, pool = objects["grant"], objects["pool"]
    grant.refresh_from_db(); pool.refresh_from_db()
    return client, url, fresh(body, grant.version, expected_pool_version=pool.version, reason="Cancelled twice"), (
        409, "direct_booking_required")


def receipt_override(w, space, client, objects, url, body):
    claim = objects["claim"]
    claim_workflow.withdraw(event_id=w.event.pk, actor=w.owner, request=w.member_session, data=cmd(claim.version))
    claim.refresh_from_db()
    return client, url, fresh(body, claim.version), (409, "claim_closed")


def request_decide(w, space, client, objects, url, body):
    accepted(client, url, body, 200)
    grant, pool = objects["grant"], objects["pool"]
    award = GrantAward.objects.get(request=grant)
    award_workflow.respond(event_id=w.event.pk, actor=w.owner, request=w.member_session, accept=True,
        data=cmd(award.version, award_revision=award.revisions.get().revision))
    grant.refresh_from_db(); pool.refresh_from_db(); award.refresh_from_db()
    return client, url, fresh(body, grant.version, expected_award_version=award.version,
        expected_pool_version=pool.version), (409, "accepted_award_immutable")


def staff_claim(w, space, client, objects, url, body):
    EventRegistration.objects.filter(pk=body["beneficiary_registration_id"]).update(status="cancelled")
    return client, url, body, (404, "staff_claim_registration_required")


# Closers that start from the world of their own route.
OWN_WORLD = {
    ADMIN + "attendance-attest": attendance_attest, ADMIN + "crew-pool": crew_pool,
    ADMIN + "direct-booking": direct_booking, ADMIN + "direct-booking-cancel": direct_booking_cancel,
    ADMIN + "receipt-override": receipt_override, ADMIN + "request-decide": request_decide,
    ADMIN + "staff-claim": staff_claim,
}
# Closers that need a claim that is still ``submitted`` (they build their own world and return the call).
CLAIM_WORLD = {
    ADMIN + "claim-correct-decision": claim_correct_decision, ADMIN + "claim-extend": claim_extend,
    ADMIN + "claim-review": claim_review,
}


def admin_closed(name, make_world, monkeypatch):
    if name in CLAIM_WORLD:
        return CLAIM_WORLD[name](make_world, monkeypatch)
    w, space, client, objects, url, body = build(name, "POST", make_world, monkeypatch)
    return OWN_WORLD[name](w, space, client, objects, url, body)


def request_submit(w, space, client, objects, url, body):
    accepted(client, url, body, 200)
    return client, url, fresh(body, 0), (409, "reimbursement_request_exists")


def request_withdraw(w, space, client, objects, url, body):
    accepted(client, url, body, 200)
    grant = objects["grant"]
    grant.refresh_from_db()
    return client, url, fresh(body, grant.version), (409, "request_not_withdrawable")


def _submitted_claim_call(name, method, make_world, monkeypatch, body_of):
    """The owner's call on a claim that has already been submitted: the route is closed to it."""
    w, space, _manager, objects, claim, _url, _body = _claim_world(make_world, monkeypatch)
    owner = client_for(w.owner, space, False)
    url = reverse(name, kwargs={"makerspace_id": space.pk, "pk": w.event.pk, **(
        {"asset_id": objects["asset"].pk} if "receipt-file-" in name and not name.endswith("create") else {})})
    return owner, url, wire(body_of(claim, objects["asset"])), (409, "claim_closed")


CLAIM_CALLS = {
    MEMBER + "claim-submit": lambda claim, asset: cmd(claim.version, current_revision=claim.current_revision_id),
    "member-event-receipt-file-create": lambda claim, asset: cmd(claim_uuid=claim.uuid, question_id="receipt",
        filename="receipt.pdf", bytes=10, mime="application/pdf"),
    "member-event-receipt-file-detail": lambda claim, asset: cmd(asset.version),
    "member-event-receipt-file-complete": lambda claim, asset: cmd(asset.version, generation=asset.generation),
}
OWN_MEMBER_WORLD = {MEMBER + "request-submit": ("POST", request_submit), MEMBER + "request-withdraw": ("POST", request_withdraw)}


def member_closed(name, method, make_world, monkeypatch):
    if name in CLAIM_CALLS:
        return _submitted_claim_call(name, method, make_world, monkeypatch, CLAIM_CALLS[name])
    w, space, client, objects, url, body = build(name, method, make_world, monkeypatch)
    return OWN_MEMBER_WORLD[name][1](w, space, client, objects, url, body)
