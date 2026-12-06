"""MEMBER-FINISH-B (1220 follow-up a): what an invitation claim does to the invitation row.

GAP-MEMBER3C asserted the response of a claim but never re-read the row, and the legacy path (admission never
configured) left the row `invited` while the configured path moved it to `requested`: a claimed invitation looked like an
unclaimed one to staff and could be claimed again. PRODUCT BUG, root cause `membership_activation._activate_membership`
(`source == "claim"` only bound the account and audited). Both paths now share one contract:

* the row leaves `invited` for `requested` and is bound to the claimer; one `membership.invitation_claimed` audit row is
  written (the legacy row records `from_state`/`to_state`);
* a second claim of the same id is the same 404 a missing id answers (`_claimable_invitations` only offers `invited`);
* staff approval (`legacy_approve_request` accepts `requested` as it accepts `invited`) activates the member and the row
  becomes `active`.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces import membership_services
from apps.makerspaces.membership_admission_settings import update_settings
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from tests.makerspaces.test_membership_j2 import client_for, manager, role, space, user

pytestmark = pytest.mark.django_db(transaction=True)
ROUTES = ["membership-invitation-claim", "membership-invitation-claim-legacy"]


def _invite(slug, *, configured):
    makerspace = space(slug)
    actor = manager(makerspace, slug + "-mgr")
    if configured:
        update_settings(actor, makerspace, {"join_mode": "approval"})
    invitee = user(slug + "-invitee")
    invite = membership_services.invite_membership(actor, makerspace, invitee.email, role(makerspace, "member"))
    assert MembershipRequest.objects.get(pk=invite.pk).state == "invited"
    return makerspace, actor, invitee, invite


def _claims(invite):
    return AuditLog.objects.filter(action="membership.invitation_claimed", target_id=str(invite.pk)).count()


@pytest.mark.parametrize("route", ROUTES)
def test_a_configured_space_turns_a_claimed_invitation_into_a_bound_request_and_refuses_a_second_claim(route):
    _space, _actor, invitee, invite = _invite("fb-claim-cfg-" + route[-6:], configured=True)
    url = reverse(route, args=[invite.pk])
    claimed = client_for(invitee).post(url)
    assert claimed.status_code == 200 and claimed.data == {"id": invite.pk, "outcome": "pending_approval"}
    row = MembershipRequest.objects.get(pk=invite.pk)
    assert (row.state, row.user_id, row.via_invite) == ("requested", invitee.pk, True)
    assert _claims(invite) == 1
    again = client_for(invitee).post(url)
    missing = client_for(invitee).post(reverse(route, args=[10**9]))
    assert (again.status_code, again.data) == (missing.status_code, missing.data) and again.status_code == 404
    assert MembershipRequest.objects.get(pk=invite.pk).state == "requested" and _claims(invite) == 1


@pytest.mark.parametrize("route", ROUTES)
def test_a_legacy_claim_consumes_the_invitation_refuses_a_second_claim_and_staff_approval_ends_it(route):
    makerspace, actor, invitee, invite = _invite("fb-claim-leg-" + route[-6:], configured=False)
    url = reverse(route, args=[invite.pk])
    claimed = client_for(invitee).post(url)
    assert claimed.status_code == 200 and claimed.data == {"id": invite.pk, "outcome": "pending_approval"}
    row = MembershipRequest.objects.get(pk=invite.pk)
    assert (row.state, row.user_id) == ("requested", invitee.pk) and _claims(invite) == 1
    audited = AuditLog.objects.get(action="membership.invitation_claimed", target_id=str(invite.pk))
    assert audited.meta == {"from_state": "invited", "to_state": "requested"}
    assert not MakerspaceMembership.objects.filter(makerspace=makerspace, user=invitee).exists()
    again = client_for(invitee).post(url)
    missing = client_for(invitee).post(reverse(route, args=[10**9]))
    assert (again.status_code, again.data) == (missing.status_code, missing.data) and again.status_code == 404
    assert _claims(invite) == 1
    membership_services.approve_request(actor, row, role(makerspace, "member"))
    assert MembershipRequest.objects.get(pk=invite.pk).state == "active"
    assert MakerspaceMembership.objects.get(makerspace=makerspace, user=invitee).status == "active"
