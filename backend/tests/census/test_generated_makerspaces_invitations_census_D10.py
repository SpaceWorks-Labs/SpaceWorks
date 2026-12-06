"""Invitation requests over every live status and command, through the real services."""
from uuid import uuid4

import pytest
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.encryption.blind_index import canonical_email
from apps.makerspaces import invitation_request_services as services
from apps.makerspaces.models import InvitationRequest, MembershipRequest
from tests.census.generated_makerspaces_census_D10 import FAMILIES, parameters
from tests.census.makerspaces_support_census_D10 import audit_row, audits_since, messages, world
from tests.census.support_census_D10 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]
FAMILY = FAMILIES[2]
STATES = {"pending", "invited", "declined"}  # a new live choice fails the test below, never vanishes
HANDLED = "This invitation request has already been handled."


def pseudonym(email):
    """The audit trail never stores an address: `audit.record` replaces it with a keyed digest of the canonical form."""
    digest = salted_hmac("apps.audit.metadata.v1", f"email:{canonical_email(email)}", algorithm="sha256").hexdigest()
    return f"hmac-sha256:{digest}"


def lead(w):
    return services.submit_invitation_request(
        w.space, name="Lead Person", email=f"  Lead-{uuid4().hex[:10]}@Example.TEST ", phone="123", message="Hi")


def lead_in(w, state):
    row = lead(w)
    if state == "invited":
        services.invite_from_request(w.actor, row, w.member_role)
    elif state == "declined":
        services.decline_request(w.actor, row)
    else:
        assert state == "pending"
    return InvitationRequest.objects.get(pk=row.pk)


def test_live_status_choices_have_a_reviewed_policy():
    assert {state for state, _ in parameters(FAMILY)} == STATES


def test_submit_creates_a_pending_lead_with_audit():
    w = world()
    offset, started = AuditLog.objects.count(), timezone.now()
    email = f"  Lead-{uuid4().hex[:10]}@Example.TEST "
    row = services.submit_invitation_request(w.space, name="Lead Person", email=email, phone="123", message="Hi")
    saved = InvitationRequest.objects.filter(pk=row.pk).values().get()
    assert (saved["status"], saved["handled_by_id"], saved["handled_at"], saved["makerspace_id"]) == (
        "pending", None, None, w.space.pk)
    assert saved["created_at"] >= started
    assert (row.name, row.email, row.phone, row.message) == ("Lead Person", email.strip().lower(), "123", "Hi")
    assert audits_since(offset) == [audit_row(None, w.space, "invitation_request.submitted", row,
                                              {"invitation_request_id": row.pk})]


@pytest.mark.parametrize("state,command", parameters(FAMILY))
def test_invitation_request_from_every_live_state_and_command(state, command):
    w = world()
    row = lead_in(w, state)
    assert row.status == state
    old = InvitationRequest.objects.filter(pk=row.pk).values().get()
    before, offset, requests = snapshot(), AuditLog.objects.count(), MembershipRequest.objects.count()
    started = timezone.now()

    def invoke():
        if command == "invite":
            return services.invite_from_request(w.actor, row, w.member_role)
        return services.decline_request(w.actor, row)

    if state != "pending":
        with pytest.raises(ValidationError) as failure:
            invoke()
        assert messages(failure.value.detail) == {"detail": HANDLED}
        assert failure.value.get_codes() == {"detail": "invalid"}
        assert snapshot() == before
        return
    result = invoke()
    target = "invited" if command == "invite" else "declined"
    saved = InvitationRequest.objects.filter(pk=row.pk).values().get()
    assert started <= saved["handled_at"] <= timezone.now()
    assert (result.pk, result.status) == (row.pk, target)
    assert saved == {**old, "status": target, "handled_by_id": w.actor.pk, "handled_at": saved["handled_at"]}
    logs = audits_since(offset)
    if command == "decline":
        assert MembershipRequest.objects.count() == requests
        assert logs == [audit_row(w.actor, w.space, "invitation_request.declined", row,
                                  {"invitation_request_id": row.pk})]
    else:
        # The ordinary invitation is issued first, then the lead is marked; chat/email notices
        # belong to the invitation path and are not claimed here.
        assert MembershipRequest.objects.count() == requests + 1
        invitation = MembershipRequest.objects.latest("pk")
        assert (invitation.kind, invitation.state, invitation.invite_email, invitation.invited_by_id,
                invitation.assigned_role_id, invitation.makerspace_id) == (
            "invite", "invited", row.email, w.actor.pk, w.member_role.pk, w.space.pk)
        mine = [item for item in logs if item[0] in {"membership.invited", "invitation_request.invited"}]
        assert mine == [
            audit_row(w.actor, w.space, "membership.invited", invitation,
                      {"role_id": w.member_role.pk, "invite_email": pseudonym(row.email)}),
            audit_row(w.actor, w.space, "invitation_request.invited", row, {
                "invitation_request_id": row.pk, "membership_request_id": invitation.pk,
                "role_id": w.member_role.pk})]
        assert logs[-1] == mine[-1]
    # The decision is final: replay and the opposite command refuse identically and write nothing.
    after = snapshot()
    for again in (services.decline_request, lambda actor, item: services.invite_from_request(
            actor, item, w.member_role)):
        with pytest.raises(ValidationError) as replay:
            again(w.actor, row)
        assert messages(replay.value.detail) == {"detail": HANDLED}
        assert snapshot() == after
