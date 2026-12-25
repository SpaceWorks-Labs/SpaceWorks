"""A1 community HTTP commands; decision 223(k), gates 517/520, standing 494/524."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.makerspaces.guardian_change import record_version
from tests.admin_api.route_helpers_cx11a_a1 import Command, cycle, model, setup, snapshot
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]

CASES = (
    ("admin-community-policy", "get", "", ""),
    ("admin-community-policy", "patch", "minors", "makerspace.community_policy_updated"),
    ("admin-community-policy", "patch", "volunteer_credit", "makerspace.community_policy_updated"),
    ("admin-community-policy", "patch", "join_funnel", "makerspace.community_policy_updated"),
    ("admin-minors", "post", "minors", "membership.minor_recorded"),
    ("admin-minor-clear", "post", "minors", "membership.minor_cleared"),
    ("admin-minor-consent-record", "get", "minors", ""),
    ("admin-minor-consent-record", "post", "minors", "membership.guardian_consent_signed"),
    ("admin-guardian-consent-revoke", "post", "minors", "membership.guardian_consent_revoked"),
    ("admin-guardian-terms", "get", "minors", ""),
    ("admin-guardian-terms", "post", "minors", "membership.guardian_terms_published"),
    ("admin-volunteer-credits", "get", "volunteer_credit", ""),
    ("admin-volunteer-credit-void", "post", "volunteer_credit", "membership.volunteer_credit_voided"),
    ("admin-volunteer-hours", "post", "volunteer_credit", "membership.volunteer_hours_logged"),
    ("admin-volunteer-hours-decide", "post", "volunteer_credit", "membership.volunteer_hours_decided"),
)


def commands_for(world, name, method, feature, audit):
    space, actor, _, _, memberships = world
    terms = model("GuardianConsentTerms").objects.create(makerspace=space, body="Retained terms", version="seed")
    policy = model("CommunityPolicy").objects.create(makerspace=space, volunteer_minutes_per_credit=60,
        volunteer_credit_kind="discount", volunteer_credit_amount=5)
    commands = []
    for i, membership in enumerate(memberships):
        kwargs, body = {"makerspace_id": space.pk}, {}
        profile = model("MinorProfile").objects.create(makerspace=space, user=membership.user,
            declared_under_age=True, guardian_name="Retained guardian")
        consent = model("GuardianConsent").objects.create(makerspace=space, profile=profile, terms=terms,
            terms_version=terms.version, method="staff_recorded", signed_name="Seed guardian",
            signed_at=timezone.now(), valid_until=timezone.now() + timedelta(days=30))
        entry = model("VolunteerHourEntry").objects.create(makerspace=space, member=membership.user,
            minutes=60, worked_on=timezone.now().date(), description=f"Retained work {i}")
        credit = model("VolunteerCredit").objects.create(makerspace=space, member=membership.user,
            minutes_converted=0, kind="discount", amount=5, currency="inr")
        if name == "admin-community-policy" and method == "patch":
            field, value = {"minors": ("consent_valid_days", 30 + i),
                "volunteer_credit": ("volunteer_minutes_per_credit", 90 + i),
                "join_funnel": ("join_followup_delay_hours", 40 + i)}[feature]
            body = {field: value}
        elif name == "admin-minors":
            body = {"user_id": membership.user_id, "declared_under_age": True, "guardian_name": "Desk guardian",
                    "record_version": record_version(profile)}
        elif name == "admin-minor-clear":
            kwargs["profile_id"] = profile.pk
        elif name == "admin-minor-consent-record":
            kwargs["profile_id"] = profile.pk
            if method == "post":
                body = {"accepted": True, "signed_name": "Desk guardian", "operation_id": str(uuid4())}
        elif name == "admin-guardian-consent-revoke":
            kwargs["consent_id"] = consent.pk
        elif name == "admin-guardian-terms" and method == "post":
            body = {"version": f"desk-{i}", "body": f"Signed text {i}"}
        elif name == "admin-volunteer-credit-void":
            kwargs["credit_id"], body = credit.pk, {"reason": "Desk correction"}
        elif name == "admin-volunteer-hours":
            body = {"member_id": membership.user_id, "minutes": 60,
                    "worked_on": timezone.now().date().isoformat(), "description": f"Desk hours {i}"}
        elif name == "admin-volunteer-hours-decide":
            kwargs["entry_id"], body = entry.pk, {"approve": True, "note": "Verified at desk"}

        def inspect(response, profile=profile, consent=consent, entry=entry, credit=credit,
                    body=body, membership=membership, i=i):
            data = response.data
            if name == "admin-community-policy":
                policy.refresh_from_db()
                if method == "patch":
                    assert data[field] == body[field] == getattr(policy, field)
                else:
                    assert data["volunteer_minutes_per_credit"] == policy.volunteer_minutes_per_credit == 60
            elif name == "admin-minors":
                profile.refresh_from_db()
                assert (data["id"], data["user_id"], profile.guardian_name) == (
                    profile.pk, membership.user_id, "Desk guardian")
                assert "date_of_birth" not in data
            elif name == "admin-minor-clear":
                profile.refresh_from_db()
                assert data["id"] == profile.pk
                assert profile.cleared_at is not None
                assert profile.consents.filter(pk=consent.pk).count() == 1
            elif name == "admin-minor-consent-record":
                if method == "get":
                    assert [row["id"] for row in data] == [consent.pk]
                    assert data[0]["is_live"] is True
                else:
                    signed = model("GuardianConsent").objects.get(pk=data["id"])
                    assert (signed.profile_id, signed.operation_id, signed.terms_id, signed.method) == (
                        profile.pk, body["operation_id"], terms.pk, "staff_recorded")
                    assert signed.signed_name == "Desk guardian"
                    # The real operation id is a consumed receipt: on-state replay is read-only.
                    from django.urls import reverse
                    retained = snapshot(space)
                    with no_domain_writes():
                        replay = world[2].post(reverse(name, kwargs={"makerspace_id": space.pk,
                            "profile_id": profile.pk}), body, format="json")
                    assert response_pair(replay) == (201, None)
                    assert replay.data == data
                    assert snapshot(space) == retained
            elif name == "admin-guardian-consent-revoke":
                consent.refresh_from_db()
                assert data["id"] == consent.pk
                assert (consent.revoked_at is not None, consent.revoked_by_id) == (True, actor.pk)
            elif name == "admin-guardian-terms":
                if method == "get":
                    assert [row["id"] for row in data] == [terms.pk]
                else:
                    saved = model("GuardianConsentTerms").objects.get(pk=data["id"])
                    assert (saved.body, saved.version, saved.is_active) == (body["body"], body["version"], True)
                    terms.refresh_from_db()
                    assert terms.is_active is False
                    assert model("GuardianConsent").objects.filter(terms=terms).count() == 2
            elif name == "admin-volunteer-credits":
                assert data["count"] == 2
                assert {row["id"] for row in data["results"]} == set(
                    model("VolunteerCredit").objects.filter(makerspace=space).values_list("pk", flat=True))
            elif name == "admin-volunteer-credit-void":
                credit.refresh_from_db()
                assert (data["id"], credit.status, credit.void_reason) == (credit.pk, "void", body["reason"])
            else:
                saved = model("VolunteerHourEntry").objects.get(pk=data["id"])
                assert (saved.member_id, saved.minutes, saved.status, saved.reviewed_by_id) == (
                    membership.user_id, 60, "approved", actor.pk)
                if name.endswith("decide"):
                    assert saved.pk == entry.pk
                earned = model("VolunteerCredit").objects.filter(member=membership.user, makerspace=space).exclude(pk=credit.pk)
                assert list(earned.values_list("kind", "amount", "minutes_converted")) == [("discount", 5, 60)]
        status = 201 if method == "post" and name in {
            "admin-minors", "admin-minor-consent-record", "admin-guardian-terms", "admin-volunteer-hours"} else 200
        commands.append(Command(name, method, kwargs, body, inspect, status, audit))
    return commands


PARAMETERS = [(case, key) for case in CASES for key in (
    ("membership", "member_accounts", f"membership.{case[2]}") if case[2] else ("membership", "member_accounts"))]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("case,switch", PARAMETERS)
def test_community_route_retains_effect_and_refuses_replay_before_writes(case, switch, native):
    world = setup(native)
    commands = commands_for(world, *case)
    # Policy field edits use CommunityError (403), unlike concealed feature routes.
    off = (403, "feature_disabled") if case[0] == "admin-community-policy" and "." in switch else None
    # 535: an identical policy PATCH is a no-op, while a changed disabled field
    # still refuses. Both probes retain the SQL fence and complete row snapshot.
    cycle(world, native, switch, commands, off=off, replay_off=(200, None) if off else None)
