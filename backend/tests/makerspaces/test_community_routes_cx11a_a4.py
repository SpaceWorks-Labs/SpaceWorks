"""A4 guardian and volunteer consumers retain the actual consent/hour/credit rows."""
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from apps.makerspaces import minors, volunteer_hours
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.events.checkin_helpers import make_member
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.minors"])
def test_guardian_sign_revoke_page_and_minor_own_status_retained(native, key):
    space, _, _, rows = world(native)
    guardian, actor = rows["membership"].user, rows["role"].member
    child = make_member(space, username="a4-child")
    peer = make_member(space, username="a4-unrelated-guardian")
    apps.get_model("makerspaces", "CommunityPolicy").objects.update_or_create(
        makerspace=space, defaults={"minors_admitted": True})
    minors.publish_terms(actor, space, "Guardian terms A4", "a4")
    profile = minors.record_minor(actor, space, child, declared_under_age=True, guardian_user=guardian)
    client, child_client, peer_client = [member_client(u, native) for u in (guardian, child, peer)]
    kwargs = {"makerspace_id": space.pk, "profile_id": profile.pk}
    page = {"makerspace_id": space.pk}
    body = {"accepted": True, "signed_name": "A4 Guardian", "operation_id": str(uuid4())}
    signed = exact(send(client, "member-guardian-consent-sign", kwargs, body), 201)
    consent = apps.get_model("makerspaces", "GuardianConsent").objects.get(pk=signed["id"])
    assert (consent.profile_id, consent.terms_version, consent.method, consent.revoked_at) == (
        profile.pk, "a4", "guardian_account", None)
    audit(space, "membership.guardian_consent_signed", consent)
    assert exact(send(child_client, "member-own-guardian-consent", page, method="get"))["state"] == "current"
    exact(send(client, "member-guardian-consent-revoke", kwargs))
    consent.refresh_from_db()
    assert consent.revoked_at is not None
    audit(space, "membership.guardian_consent_revoked", consent)
    second_body = {**body, "operation_id": str(uuid4())}
    second = exact(send(client, "member-guardian-consent-sign", kwargs, second_body), 201)
    def outsiders():
        # Personal community utilities (494/486) show only the caller's own rows.
        # The addressed dependent is owner-scoped before any switch (520).
        for name in ("member-guardian-consent-sign", "member-guardian-consent-revoke"):
            with no_domain_writes():
                exact(send(peer_client, name, kwargs, body), 404, "not_found")
    def reads():
        data = exact(send(client, "member-guardian-consents", page, method="get"))
        assert [d["profile_id"] for d in data["dependents"]] == [profile.pk]
        assert {c["id"] for c in data["dependents"][0]["consents"]} == {consent.pk, second["id"]}
        assert exact(send(child_client, "member-own-guardian-consent", page, method="get"))["state"] == "current"
        assert exact(send(peer_client, "member-guardian-consents", page, method="get"))["dependents"] == []
        assert exact(send(peer_client, "member-own-guardian-consent", page, method="get"))["state"] == "not_applicable"
    reads()
    probes = [lambda fresh, n=n: send(client, n, kwargs, second_body, fresh=fresh)
              for n in ("member-guardian-consent-sign", "member-guardian-consent-revoke")]
    probes += [lambda fresh: send(client, "member-guardian-consents", page, method="get"),
               lambda fresh: send(child_client, "member-own-guardian-consent", page, method="get")]
    def restored():
        reads()
        assert exact(send(client, "member-guardian-consent-sign", kwargs, second_body), 201)["id"] == second["id"]
        exact(send(client, "member-guardian-consent-revoke", kwargs))
        assert apps.get_model("makerspaces", "GuardianConsent").objects.get(pk=second["id"]).revoked_at is not None
        again = exact(send(client, "member-guardian-consent-sign", kwargs,
            {**body, "operation_id": str(uuid4())}), 201)
        assert again["id"] not in {consent.pk, second["id"]}
    off_restore(space, key, probes, off=(404, "module_disabled" if key == "membership" else "feature_disabled"),
                outsider=outsiders, restored=restored)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.volunteer_credit"])
def test_volunteer_log_and_personal_hours_credits_return_exact_own_rows(native, key):
    space, _, _, rows = world(native)
    user, actor = rows["membership"].user, rows["role"].member
    from tests.events.ticketing_helpers import account
    peer = account("a4-volunteer-outsider")
    client, other = member_client(user, native), member_client(peer, native)
    kwargs, name = {"makerspace_id": space.pk}, "member-volunteer-hours"
    body = {"minutes": 60, "worked_on": timezone.localdate().isoformat(), "description": "A4 desk service"}
    result = exact(send(client, name, kwargs, body), 201)
    entry = apps.get_model("makerspaces", "VolunteerHourEntry").objects.get(pk=result["id"])
    assert (entry.member_id, entry.minutes, entry.status) == (user.pk, 60, "pending")
    audit(space, "membership.volunteer_hours_logged", entry)
    apps.get_model("makerspaces", "CommunityPolicy").objects.update_or_create(makerspace=space,
        defaults={"volunteer_minutes_per_credit": 60, "volunteer_credit_kind": "free_days", "volunteer_credit_days": 1})
    volunteer_hours.review_entry(actor, entry, approve=True)
    credit = apps.get_model("makerspaces", "VolunteerCredit").objects.get(member=user, makerspace=space)
    assert (credit.minutes_converted, credit.days, credit.status) == (60, 1, "available")
    def reads():
        data = exact(send(client, name, kwargs, method="get"))
        assert [(r["id"], r["minutes"], r["status"]) for r in data] == [(entry.pk, 60, "approved")]
        data = exact(send(client, "member-volunteer-credits", kwargs, method="get"))
        assert [(r["id"], r["days"], r["status"]) for r in data] == [(credit.pk, 1, "available")]
        for route in (name, "member-volunteer-credits"):
            assert exact(send(other, route, kwargs, method="get")) == []  # 486: own utility, no borrowed standing
    reads()
    def outsider():
        # Logging needs a member, but reads remain personal empty projections (486/494).
        off_code = "module_disabled" if key == "membership" else "feature_disabled"
        for route in (name, "member-volunteer-credits"):
            from apps.makerspaces.platform import module_enabled, feature_enabled
            on = module_enabled(space, "membership") and feature_enabled(space, "membership.volunteer_credit")
            with no_domain_writes():
                response = send(other, route, kwargs, method="get")
            if on:
                assert exact(response) == []
            else:
                exact(response, 404, off_code)
        with no_domain_writes():
            response = send(other, name, kwargs, body)
        if on:
            exact(response, 403, "membership_required")
        else:
            exact(response, 404, off_code)
    def restored():
        reads()
        result = exact(send(client, name, kwargs, body), 201)
        assert result["id"] != entry.pk
        again = type(entry).objects.get(pk=result["id"])
        assert (again.member_id, again.minutes, again.status) == (user.pk, 60, "pending")
        audit(space, "membership.volunteer_hours_logged", again)
    off_restore(space, key, [lambda fresh: send(client, name, kwargs, body),
        lambda fresh: send(client, name, kwargs, method="get"),
        lambda fresh: send(client, "member-volunteer-credits", kwargs, method="get")],
        off=(404, "module_disabled" if key == "membership" else "feature_disabled"), outsider=outsider, restored=restored)
