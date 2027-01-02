"""GAP-MEMBER3 (decisions 1150, 1169): HTTP edit-flow states of the minors and guardian-consent staff routes.

Live = the record is open and the edit succeeds; closed = the record is cleared / revoked / the capability is off,
and the edit is refused or is an idempotent no-op that adds no second audit row.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces import minors
from apps.makerspaces.models import GuardianConsent, GuardianConsentTerms, MinorProfile
from tests.makerspaces.l4_helpers import features_off
from tests.makerspaces.test_minors_consent import _born, _connect, _record, _setup, _sign

pytestmark = pytest.mark.django_db(transaction=True)


def _second_world(slug):
    """A second space with unique people (the shared `_setup` always names its staff account `manager`)."""
    from apps.makerspaces.models import CommunityPolicy
    from tests.makerspaces.l4_helpers import features_on
    from tests.makerspaces.test_membership_j1 import manager, space, user
    other = space(slug)
    other.enabled_modules = sorted(set(other.enabled_modules or []) | {"membership"})
    other.save(update_fields=["enabled_modules"])
    features_on(other, "minors")
    CommunityPolicy.objects.create(makerspace=other, minors_admitted=True)
    staff, child = manager(other, f"{slug}-mgr"), user(f"{slug}-child")
    minors.publish_terms(staff, other, "I consent.", "v1")
    return other, staff, child


def _staff(actor):
    client = APIClient()
    client.force_authenticate(actor)
    return client


def _url(name, space, *rest):
    return reverse(name, args=[space.pk, *rest])


def test_recording_a_minor_is_201_and_a_second_record_updates_the_same_profile_without_a_duplicate():
    space, staff, child = _setup("gmem3-min-record")
    _connect(space, child)
    body = {"user_id": child.pk, "date_of_birth": _born(12)}
    first = _staff(staff).post(_url("admin-minors", space), body, format="json")
    assert first.status_code == 201
    again = _staff(staff).post(_url("admin-minors", space), body, format="json")
    assert (again.status_code, str(again.data["code"])) == (409, "minor_already_recorded")  # it may only create (screens-07 r5 F1)
    second = _staff(staff).post(_url("admin-minors", space), {**body, "record_version": first.data["record_version"]}, format="json")
    assert second.status_code == 201 and second.data["id"] == first.data["id"]
    assert MinorProfile.objects.filter(makerspace=space, user=child).count() == 1


def test_an_address_shared_by_an_account_and_a_walk_in_asks_which_one_is_meant():
    from apps.accounts.models import User

    space, staff, child = _setup("gmem3-min-shared")
    User.objects.filter(pk=child.pk).update(email="shared@example.test")
    walk_in = User.objects.create_user(username="gmem3-desk", email="shared@example.test", is_walk_in=True)
    body = {"user_email": "Shared@example.test", "date_of_birth": _born(12)}
    _connect(space, walk_in)
    alone = _staff(staff).post(_url("admin-minors", space), body, format="json")
    assert alone.status_code == 201 and alone.data["user_id"] == walk_in.pk  # the only one this space knows
    _connect(space, child)
    refused = _staff(staff).post(_url("admin-minors", space), body, format="json")
    assert refused.status_code == 400
    assert str(child.pk) in refused.data["user_email"][0] and str(walk_in.pk) in refused.data["user_email"][0]
    assert not MinorProfile.objects.filter(makerspace=space, user=child).exists()


def test_recording_refuses_an_adult_birth_date_and_a_switched_off_capability_exactly():
    space, staff, child = _setup("gmem3-min-refuse")
    _connect(space, child)
    adult = _staff(staff).post(_url("admin-minors", space), {"user_id": child.pk, "date_of_birth": _born(30)}, format="json")
    assert adult.status_code == 400
    assert not MinorProfile.objects.filter(makerspace=space, user=child).exists()
    features_off(space, "minors")
    off = _staff(staff).post(_url("admin-minors", space), {"user_id": child.pk, "date_of_birth": _born(12)}, format="json")
    assert off.status_code == 404
    assert not MinorProfile.objects.filter(makerspace=space, user=child).exists()


def test_clearing_a_minor_is_200_once_and_a_second_clear_is_idempotent_with_one_audit_row():
    space, staff, child = _setup("gmem3-min-clear")
    profile = _record(space, staff, child)
    url = _url("admin-minor-clear", space, profile.pk)
    assert _staff(staff).post(url).status_code == 200
    profile.refresh_from_db()
    stamp = profile.cleared_at
    assert stamp is not None
    assert _staff(staff).post(url).status_code == 200
    profile.refresh_from_db()
    assert profile.cleared_at == stamp
    assert AuditLog.objects.filter(makerspace=space, action="membership.minor_cleared").count() == 1


def test_a_missing_profile_and_a_profile_of_another_space_answer_the_same_404_on_clear_and_consent():
    space, staff, child = _setup("gmem3-min-foreign")
    other, other_staff, other_child = _second_world("gmem3-min-foreign-b")
    foreign = _record(other, other_staff, other_child)
    for name in ("admin-minor-clear", "admin-minor-consent-record"):
        missing = _staff(staff).post(_url(name, space, 999999), {"signed_name": "X", "accepted": True}, format="json")
        theirs = _staff(staff).post(_url(name, space, foreign.pk), {"signed_name": "X", "accepted": True}, format="json")
        assert missing.status_code == theirs.status_code == 404
        assert missing.data == theirs.data
    foreign.refresh_from_db()
    assert foreign.cleared_at is None and not foreign.consents.exists()


def test_a_desk_consent_is_201_and_is_refused_409_when_no_terms_are_published():
    space, staff, child = _setup("gmem3-min-consent", terms=False)
    profile = _record(space, staff, child)
    url = _url("admin-minor-consent-record", space, profile.pk)
    body = {"signed_name": "Pat Guardian", "accepted": True}
    refused = _staff(staff).post(url, body, format="json")
    assert (refused.status_code, refused.data["code"]) == (409, "guardian_terms_missing")
    assert not GuardianConsent.objects.filter(profile=profile).exists()
    minors.publish_terms(staff, space, "I consent.", "v1")
    ok = _staff(staff).post(url, body, format="json")
    assert ok.status_code == 201
    assert GuardianConsent.objects.filter(profile=profile, revoked_at__isnull=True).count() == 1


def test_a_desk_consent_requires_the_explicit_acceptance():
    space, staff, child = _setup("gmem3-min-accept")
    profile = _record(space, staff, child)
    refused = _staff(staff).post(_url("admin-minor-consent-record", space, profile.pk),
                                 {"signed_name": "Pat Guardian", "accepted": False}, format="json")
    assert refused.status_code == 400
    assert not GuardianConsent.objects.filter(profile=profile).exists()


def test_revoking_a_consent_is_200_once_then_idempotent_and_a_foreign_consent_is_the_missing_404():
    space, staff, child = _setup("gmem3-min-revoke")
    profile = _record(space, staff, child)
    consent = _sign(profile, staff)
    url = _url("admin-guardian-consent-revoke", space, consent.pk)
    assert _staff(staff).post(url).status_code == 200
    consent.refresh_from_db()
    stamp = consent.revoked_at
    assert stamp is not None
    assert _staff(staff).post(url).status_code == 200
    consent.refresh_from_db()
    assert consent.revoked_at == stamp
    assert AuditLog.objects.filter(makerspace=space, action="membership.guardian_consent_revoked").count() == 1
    other, other_staff, other_child = _second_world("gmem3-min-revoke-b")
    foreign = _sign(_record(other, other_staff, other_child), other_staff)
    missing = _staff(staff).post(_url("admin-guardian-consent-revoke", space, 999999))
    theirs = _staff(staff).post(_url("admin-guardian-consent-revoke", space, foreign.pk))
    assert missing.status_code == theirs.status_code == 404 and missing.data == theirs.data
    foreign.refresh_from_db()
    assert foreign.revoked_at is None


def test_publishing_guardian_terms_is_201_supersedes_the_old_text_and_refuses_a_repeated_version():
    from tests.accounts.reauth_helpers import force_recent_authenticate
    space, staff, _child = _setup("gmem3-min-terms", terms=False)
    url = _url("admin-guardian-terms", space)
    client = APIClient()
    force_recent_authenticate(client, staff)  # line-web-02-r2 F5: publishing needs a recent re-authentication
    first = client.post(url, {"body": "First text.", "version": "v1"}, format="json")
    assert first.status_code == 201
    second = client.post(url, {"body": "Second text.", "version": "v2"}, format="json")
    assert second.status_code == 201
    assert list(GuardianConsentTerms.objects.filter(makerspace=space, is_active=True).values_list("version", flat=True)) == ["v2"]
    repeat = client.post(url, {"body": "Again.", "version": "v2"}, format="json")
    assert repeat.status_code == 400 and "version" in repeat.data
    assert GuardianConsentTerms.objects.filter(makerspace=space).count() == 2
    features_off(space, "minors")
    off = client.post(url, {"body": "Third.", "version": "v3"}, format="json")
    assert off.status_code == 404
    assert GuardianConsentTerms.objects.filter(makerspace=space).count() == 2


def _guardian_world(slug):
    space, staff, child = _setup(slug)
    guardian, stranger = _user(f"{slug}-guardian"), _user(f"{slug}-stranger")
    _connect(space, child, guardian, stranger)
    profile = _record(space, staff, child, guardian_user=guardian)
    return space, staff, profile, guardian, stranger


def _user(name):
    from tests.makerspaces.test_membership_j1 import user
    return user(name)


def _member_url(name, space, profile):
    return reverse(name, args=[space.pk, profile.pk])


def test_the_named_guardian_signs_once_per_operation_and_revokes_then_a_second_revoke_has_nothing_left():
    space, _staff_user, profile, guardian, _stranger = _guardian_world("gmem3-gd-life")
    client = _staff(guardian)
    sign = _member_url("member-guardian-consent-sign", space, profile)
    body = {"signed_name": "Guardian Person", "accepted": True, "operation_id": "gmem3-op-1"}
    first = client.post(sign, body, format="json")
    again = client.post(sign, body, format="json")
    assert first.status_code == again.status_code == 201 and first.data["id"] == again.data["id"]
    assert GuardianConsent.objects.filter(profile=profile).count() == 1
    revoke = _member_url("member-guardian-consent-revoke", space, profile)
    revoked = client.post(revoke)
    assert revoked.status_code == 200 and [row["id"] for row in revoked.data] == [first.data["id"]]
    nothing = client.post(revoke)
    assert nothing.status_code == 200 and nothing.data == []
    assert AuditLog.objects.filter(makerspace=space, action="membership.guardian_consent_revoked").count() == 1


def test_a_stranger_a_cleared_minor_and_a_missing_minor_all_answer_the_same_404_on_sign_and_revoke():
    space, staff, profile, guardian, stranger = _guardian_world("gmem3-gd-closed")
    body = {"signed_name": "Not Me", "accepted": True}
    for name, payload in (("member-guardian-consent-sign", body), ("member-guardian-consent-revoke", None)):
        missing = _staff(stranger).post(reverse(name, args=[space.pk, 999999]), payload, format="json")
        not_guardian = _staff(stranger).post(_member_url(name, space, profile), payload, format="json")
        assert (missing.status_code, missing.data["code"]) == (404, "not_found"), name
        assert not_guardian.status_code == 404 and not_guardian.data == missing.data, name
    assert not GuardianConsent.objects.filter(profile=profile).exists()
    assert _staff(staff).post(_url("admin-minor-clear", space, profile.pk)).status_code == 200
    cleared = _staff(guardian).post(_member_url("member-guardian-consent-sign", space, profile), body, format="json")
    assert (cleared.status_code, cleared.data["code"]) == (404, "not_found")
    assert not GuardianConsent.objects.filter(profile=profile).exists()


def test_signing_needs_published_terms_the_explicit_acceptance_and_the_switch():
    space, staff, profile, guardian, _stranger = _guardian_world("gmem3-gd-gates")
    url = _member_url("member-guardian-consent-sign", space, profile)
    refused = _staff(guardian).post(url, {"signed_name": "G", "accepted": False}, format="json")
    assert refused.status_code == 400
    features_off(space, "minors")
    off = _staff(guardian).post(url, {"signed_name": "Guardian Person", "accepted": True}, format="json")
    assert off.status_code == 404
    assert not GuardianConsent.objects.filter(profile=profile).exists()
