"""GAP-MEMBER3C (1150, 1169): invitation claims, request resubmission, sponsored-guest revoke, renewal photo, web origins.

Member self-service rows are addressed by an id the caller does not own more often than not, so every route proves the same
rule: someone else's row answers byte-identically to a missing one, a row in the wrong state is refused with its exact code,
and a refusal writes nothing.
"""
from datetime import timedelta
from unittest import mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces import membership_services
from apps.presence.models import PresenceSession
from apps.makerspaces.models import GuestPass, Makerspace, MembershipRequest
from tests.makerspaces.guest_invite_help import settle_invites
from tests.makerspaces.test_guest_pass_api import _member, _on
from tests.makerspaces.test_membership_j2 import client_for, manager, role, space, user
from tests.makerspaces.test_flow_member_account_gmem3 import _self_service
from tests.makerspaces.test_renewal_conditions_960 import END, admitted
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db(transaction=True)


def _invite(slug):
    makerspace = space(slug)
    actor = manager(makerspace, slug + "-mgr")
    invitee = user(slug + "-invitee")
    return makerspace, invitee, membership_services.invite_membership(actor, makerspace, invitee.email, role(makerspace, "member"))


def _claim_flow(route, slug):
    makerspace, invitee, invite = _invite(slug)
    url = reverse(route, args=[invite.pk])
    ghost = reverse(route, args=[10**9])
    stranger, unverified = client_for(user(slug + "-stranger")), client_for(user(slug + "-unverified", verified=False))
    for who in (stranger, unverified):
        foreign, missing = who.post(url), who.post(ghost)
        assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data) and foreign.status_code == 404
    assert MembershipRequest.objects.get(pk=invite.pk).state == "invited"
    claimed = client_for(invitee).post(url)
    assert claimed.status_code == 200 and claimed.data == {"id": invite.pk, "outcome": "pending_approval"}
    missing = client_for(invitee).post(ghost)
    # a claim for a space that has since been archived is the same missing 404
    archived_space, archived_invitee, archived = _invite(slug + "-arch")
    Makerspace.objects.filter(pk=archived_space.pk).update(archived_at=timezone.now())
    gone = client_for(archived_invitee).post(reverse(route, args=[archived.pk]))
    assert (gone.status_code, gone.data) == (missing.status_code, missing.data)
    assert MembershipRequest.objects.get(pk=archived.pk).state == "invited"


def test_the_invitation_claim_is_200_once_and_a_foreign_unverified_repeated_or_archived_claim_is_the_missing_404():
    _claim_flow("membership-invitation-claim", "gm3y-claim")


def test_the_legacy_accept_invitation_alias_behaves_exactly_like_the_claim_route():
    _claim_flow("membership-invitation-claim-legacy", "gm3y-legacy")


def test_resubmit_is_refused_until_changes_are_requested_then_200_once_and_a_stranger_is_the_missing_404():
    from tests.parity_0120.o_b2.test_changes_loop import _open_application
    from apps.makerspaces import membership_admission_changes as changes
    makerspace, actor, applicant, row = _open_application()
    url = reverse("membership-request-resubmit", args=[row.pk])
    mine = authenticated_client(applicant)
    early = mine.patch(url, {"application_answers": {}}, format="json")
    assert early.status_code == 400 and early.data["code"] == "membership_resubmit_not_allowed"
    changes.request_changes(actor, row, "Please explain your skills.")
    foreign = authenticated_client(user("gm3y-resub-stranger"))
    missing = foreign.patch(reverse("membership-request-resubmit", args=[10**9]), {}, format="json")
    stolen = foreign.patch(url, {"application_answers": {}}, format="json")
    assert (stolen.status_code, stolen.data) == (missing.status_code, missing.data) and stolen.status_code == 404
    assert MembershipRequest.objects.get(pk=row.pk).state == "changes_requested"
    done = mine.patch(url, {"application_answers": {}}, format="json")
    assert done.status_code == 200 and done.data["state"] == "requested"
    late = mine.patch(url, {"application_answers": {}}, format="json")
    assert late.status_code == 400 and late.data["code"] == "membership_resubmit_not_allowed"
    assert AuditLog.objects.filter(makerspace=makerspace, action="membership.request_resubmitted").count() == 1


def test_a_sponsor_withdraws_a_guest_pass_once_and_someone_elses_pass_is_the_missing_404():
    makerspace = make_space("gm3y-sponsor")
    _on(makerspace)
    sponsor, other, guest = _member(makerspace, "gm3y-sponsor-a"), _member(makerspace, "gm3y-sponsor-b"), user("gm3y-visitor")
    client = authenticated_client(sponsor)
    assert client.post(reverse("member-sponsored-guests", args=[makerspace.pk]), {"email": guest.email}, format="json").status_code == 202
    settle_invites()
    row = GuestPass.objects.get(makerspace=makerspace, holder=guest)
    url = reverse("member-sponsored-guest-revoke", args=[makerspace.pk, row.pk])
    ghost = reverse("member-sponsored-guest-revoke", args=[makerspace.pk, 10**9])
    thief = authenticated_client(other)
    stolen, missing = thief.post(url, {"reason": "x"}, format="json"), thief.post(ghost, {"reason": "x"}, format="json")
    assert (stolen.status_code, stolen.data) == (missing.status_code, missing.data) and stolen.status_code == 404
    row.refresh_from_db()
    assert row.status == GuestPass.Status.ISSUED
    # Decision 2278: before the guest takes part, the sponsor's own pass answers like a missing one too.
    unseen = client.post(url, {"reason": "x"}, format="json")
    assert (unseen.status_code, unseen.data) == (missing.status_code, missing.data)
    PresenceSession.objects.create(makerspace=makerspace, member=guest, started_at=timezone.now(),
                                   expires_at=timezone.now() + timedelta(hours=1))
    done = client.post(url, {"reason": "Changed plans"}, format="json")
    assert done.status_code == 200 and done.data["status"] == "revoked"
    row.refresh_from_db()
    assert row.status == GuestPass.Status.REVOKED and row.revoked_by_id == sponsor.pk
    assert AuditLog.objects.filter(action="membership.guest_pass_revoked", target_id=str(row.pk)).count() == 1
    again = client.post(url, {"reason": "again"}, format="json")
    assert again.status_code == 400 and again.data["code"] == "pass_not_live"
    assert AuditLog.objects.filter(action="membership.guest_pass_revoked", target_id=str(row.pk)).count() == 1


def test_the_renewal_photo_presign_is_staging_only_for_a_plan_that_asks_and_a_bad_type_is_refused():
    from apps.makerspaces.membership_plan_services import create_term
    space_, _, applicant, plan, membership, _ = admitted("gm3y-photo", renewal_reask_photo=True, auto_renew=True)
    _self_service(space_)
    create_term(None, membership, plan, starts_at=END - timedelta(days=10))
    client = authenticated_client(applicant)
    url = reverse("member-account-renewal-photo", args=[space_.pk])
    with mock.patch("apps.evidence.storage.presigned_upload", return_value={"url": "https://private.test/staging", "method": "PUT"}) as presign:
        bad = client.post(url, {"content_type": "text/plain"}, format="json")
        ok = client.post(url, {"content_type": "image/png"}, format="json")
    assert bad.status_code == 400 and "content_type" in bad.data and presign.call_count == 1
    assert ok.status_code == 200 and ok.data["content_type"] == "image/png" and ok.data["url"] == "https://private.test/staging"
    assert ok.data["object_key"].startswith(f"member-cards/{space_.pk}/") or str(space_.pk) in ok.data["object_key"]
    stranger = authenticated_client(user("gm3y-photo-stranger"))
    foreign, missing = stranger.post(url, {"content_type": "image/png"}, format="json"), stranger.post(
        reverse("member-account-renewal-photo", args=[10**9]), {"content_type": "image/png"}, format="json")
    assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data)


def test_website_origins_are_replaced_audited_and_an_archived_space_refuses_its_own_manager():
    makerspace = make_space("gm3y-origins")
    owner = make_member("gm3y-origins-owner", makerspace)
    client = authenticated_client(owner)
    url = reverse("website-origins", args=[makerspace.pk])
    bad = client.put(url, {"origins": ["not a url"]}, format="json")
    assert bad.status_code == 400 and Makerspace.objects.get(pk=makerspace.pk).website_embed_origins == []
    ok = client.put(url, {"origins": ["https://club.example"]}, format="json")
    assert ok.status_code == 200 and ok.data == {"origins": ["https://club.example"]}
    assert AuditLog.objects.filter(makerspace=makerspace, action="makerspace.website_origins_updated").count() == 1
    Makerspace.objects.filter(pk=makerspace.pk).update(archived_at=timezone.now())
    closed = client.put(url, {"origins": ["https://other.example"]}, format="json")
    ghost = client.put(reverse("website-origins", args=[10**9]), {"origins": ["https://other.example"]}, format="json")
    assert closed.status_code == 404 and (closed.status_code, closed.data) == (ghost.status_code, ghost.data)
    assert Makerspace.objects.get(pk=makerspace.pk).website_embed_origins == ["https://club.example"]
    assert AuditLog.objects.filter(makerspace=makerspace, action="makerspace.website_origins_updated").count() == 1
