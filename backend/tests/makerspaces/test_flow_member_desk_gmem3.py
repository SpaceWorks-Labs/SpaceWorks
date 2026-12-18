"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states of the renewal-desk and invite-link staff routes."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.membership_admission_settings import update_settings
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.models import MembershipInviteLink
from tests.makerspaces.l4_helpers import features_on, member, plan, space_with_manager
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db


def test_an_invite_link_is_created_used_and_revoked_and_a_revoked_link_admits_nobody():
    space, manager = space_with_manager("gmem3-desk-link")
    update_settings(manager, space, {"join_mode": "invite_only"})
    features_on(space, "admission_tools")
    client = authenticated_client(manager)
    created = client.post(reverse("admin-membership-invite-links", args=[space.pk]), {"max_uses": 5}, format="json")
    assert created.status_code == 201
    code, pk = created.json()["code"], created.json()["id"]
    revoke = reverse("admin-membership-invite-link-revoke", args=[pk])
    assert client.post(revoke).status_code == 200
    stamp = MembershipInviteLink.objects.get(pk=pk).revoked_at
    assert stamp is not None
    assert client.post(revoke).status_code == 200  # idempotent: first stamp, one audit row
    assert MembershipInviteLink.objects.get(pk=pk).revoked_at == stamp
    assert AuditLog.objects.filter(makerspace=space, action="membership.invite_link_revoked").count() == 1
    joiner = authenticated_client(make_user("gmem3-desk-joiner", access_status="active", email_verified_at=timezone.now()))
    refused = joiner.post(reverse("public-membership-request", args=[space.slug]), {"invite_code": code}, format="json")
    assert refused.status_code == 404
    assert MembershipInviteLink.objects.get(pk=pk).uses == 0


def test_a_foreign_link_answers_the_missing_404_and_stays_live():
    space, manager = space_with_manager("gmem3-desk-link-a")
    other, other_manager = space_with_manager("gmem3-desk-link-b")
    features_on(space, "admission_tools")
    features_on(other, "admission_tools")
    theirs = authenticated_client(other_manager).post(
        reverse("admin-membership-invite-links", args=[other.pk]), {"max_uses": 1}, format="json").json()["id"]
    client = authenticated_client(manager)
    missing = client.post(reverse("admin-membership-invite-link-revoke", args=[999999]))
    foreign = client.post(reverse("admin-membership-invite-link-revoke", args=[theirs]))
    assert missing.status_code == foreign.status_code == 404 and missing.json() == foreign.json()
    assert MembershipInviteLink.objects.get(pk=theirs).revoked_at is None


def test_the_invite_link_use_limit_is_validated_at_the_boundary():
    space, manager = space_with_manager("gmem3-desk-limit")
    features_on(space, "admission_tools")
    url = reverse("admin-membership-invite-links", args=[space.pk])
    client = authenticated_client(manager)
    assert client.post(url, {"max_uses": 0}, format="json").status_code == 400
    assert client.post(url, {"max_uses": 10001}, format="json").status_code == 400
    assert not MembershipInviteLink.objects.filter(makerspace=space).exists()


def test_a_reminder_skips_a_member_with_no_term_and_a_member_of_another_space_without_sending():
    space, manager = space_with_manager("gmem3-desk-remind")
    other, _other_manager = space_with_manager("gmem3-desk-remind-b")
    features_on(space, "renewal_desk")
    due = member("gmem3-desk-due", space)
    create_term(manager, due, plan(space), starts_at=timezone.now() - timedelta(days=25))
    no_term = member("gmem3-desk-noterm", space)
    foreign = member("gmem3-desk-foreign", other)
    client = authenticated_client(manager)
    url = reverse("admin-membership-renewal-reminders", args=[space.pk])
    body = {"membership_ids": [due.pk, no_term.pk, foreign.pk]}
    result = client.post(url, body, format="json")
    assert result.status_code == 200
    assert result.json() == {"sent": [due.pk], "skipped": [no_term.pk, foreign.pk]}
    repeat = client.post(url, body, format="json")
    assert repeat.json() == {"sent": [], "skipped": [due.pk, no_term.pk, foreign.pk]}
    assert AuditLog.objects.filter(makerspace=space, action="membership.renewal_reminder_sent").count() == 1


def test_a_plain_member_is_refused_on_a_real_link_and_it_stays_live():
    space, manager = space_with_manager("gmem3-desk-plain")
    features_on(space, "admission_tools")
    link = authenticated_client(manager).post(
        reverse("admin-membership-invite-links", args=[space.pk]), {"max_uses": 2}, format="json").json()["id"]
    plain = authenticated_client(member("gmem3-desk-plain", space).user)
    response = plain.post(reverse("admin-membership-invite-link-revoke", args=[link]))
    assert (response.status_code, response.json()["code"]) == (404, "not_found")  # a row the member cannot manage is hidden
    assert MembershipInviteLink.objects.get(pk=link).revoked_at is None


def test_bulk_decide_and_return_policy_refuse_anonymous_and_hide_a_foreign_space():
    from rest_framework.test import APIClient

    space, manager = space_with_manager("gmem3-desk-bulk-a")
    other, _other_manager = space_with_manager("gmem3-desk-bulk-b")
    for name, verb, body in (("admin-membership-join-requests-bulk-decide", "post", {"request_ids": [1], "decision": "reject", "reason": "x"}),
                             ("admin-return-policy", "patch", {})):
        anonymous = getattr(APIClient(), verb)(reverse(name, args=[space.pk]), body, format="json")
        assert anonymous.status_code == 401, name
        client = authenticated_client(manager)
        foreign = getattr(client, verb)(reverse(name, args=[other.pk]), body, format="json")
        unknown = getattr(client, verb)(reverse(name, args=[10 ** 9]), body, format="json")
        assert foreign.status_code == unknown.status_code == 404, name
        assert foreign.json() == unknown.json(), name
