"""Seeded membership surfaces on browser and real native credentials, off and restored."""
import pytest
from django.apps import apps
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import device_grant
from tests.modules.switch_gap_helpers_cx11a import http_cycle
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = pytest.mark.django_db


def member_client(user, native):
    client = APIClient()
    if native:
        token, _, _ = issue_device_token_pair(user, device_grant(user))
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    else:
        client.force_authenticate(user)
    return client


KEYS = ("broadcasts", "ask_changes", "day_passes", "guest_passes", "minors", "volunteer_credit",
        "register_bulk", "unit_scoped_staff", "public_plans", "self_service", "self_export", "join_funnel")


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", KEYS)
def test_membership_capability_off_refuses_before_dml_and_restores_seeded_surface(key, native):
    space, staff, foreign, rows = world(native)
    member = rows["membership"].user
    if native and key in {"ask_changes", "register_bulk"}:
        # Recent authentication is owned by the server and bound to this real device family.
        from tests.modules.switch_matrix_object_helpers import client_for
        actor = rows["role"].member
        password = "CX11a fresh verification 517!"
        actor.set_password(password)
        actor.save(update_fields=["password"])
        actor.refresh_from_db()
        staff = client_for(actor, space, True)
        from apps.accounts.mfa_crypto import totp
        from apps.accounts.models_mfa import UserMFA
        from apps.makerspaces.secrets import decrypt_value
        secret = decrypt_value(UserMFA.objects.get(user=actor).secret)
        verified = staff.post("/api/v1/auth/reauth", {"password": password,
            "code": totp(secret, int(timezone.now().timestamp() // 30))}, format="json")
        assert (verified.status_code, verified.data.get("code")) == (200, None), verified.data
    client, kwargs, method, body = staff, {"makerspace_id": space.pk}, "get", {}
    names = {"broadcasts": "notifications:broadcast-create", "day_passes": "admin-day-pass-products",
             "guest_passes": "admin-guest-passes", "minors": "admin-minors",
             "volunteer_credit": "admin-volunteer-hours", "unit_scoped_staff": "admin-staff-unit-scope",
             "register_bulk": "admin-member-register-bulk", "ask_changes": "admin-membership-request-changes",
             "public_plans": "public-membership-plan-detail", "self_service": "member-account-profile",
             "self_export": "member-subject-export-list", "join_funnel": "member-join-prefill"}
    if key == "ask_changes":
        request = apps.get_model("makerspaces", "MembershipRequest").objects.create(makerspace=space, user=member,
            kind="request", state="requested", admission_managed=True, selected_plan=rows["plan"])
        kwargs["pk"], method, body = request.pk, "post", {"reason": "Please clarify your application"}
    elif key == "register_bulk":
        method, body = "post", {"action": "assign_title", "membership_ids": [rows["membership"].pk],
                                "title_id": rows["title"].pk}
    elif key == "unit_scoped_staff":
        membership = MakerspaceMembership.staff_tracks.get(makerspace=space, user=rows["role"].member)
        apps.get_model("makerspaces", "StaffUnitScope").objects.create(
            makerspace=space, membership=membership, unit=rows["unit"])
        kwargs["membership_id"] = membership.pk
    elif key == "day_passes":
        apps.get_model("makerspaces", "DayPassProduct").objects.create(makerspace=space, name="Retained day pass")
    elif key in {"guest_passes", "join_funnel"}:
        if key == "join_funnel":
            # A non-member's own pass is the prefill source; no account is invented by the endpoint.
            from tests.events.ticketing_helpers import account
            member = account("cx11a-prefill")
        now = timezone.now()
        guest = apps.get_model("makerspaces", "GuestPass").objects.create(makerspace=space, holder=member,
            kind="day", valid_from=now, valid_until=rows["event"].ends_at, pass_date=now.date())
        if key == "join_funnel":
            client, body = member_client(member, native), {"guest_pass_id": str(guest.pk)}
    elif key == "minors":
        apps.get_model("makerspaces", "MinorProfile").objects.create(
            makerspace=space, user=member, declared_under_age=True)
    elif key == "volunteer_credit":
        apps.get_model("makerspaces", "VolunteerHourEntry").objects.create(
            makerspace=space, member=member, minutes=60, worked_on=timezone.now().date(), description="Retained service")
    elif key == "public_plans":
        type(rows["plan"]).objects.filter(pk=rows["plan"].pk).update(is_public=True)
        kwargs = {"makerspace_slug": space.slug, "plan_slug": rows["plan"].slug}
    elif key in {"self_service", "self_export"}:
        client = member_client(member, native)
        if key == "self_export":
            export = apps.get_model("data_export", "DataExportJob").objects.create(makerspace=space,
                requested_by=member, fidelity="SUBJECT", object_key="cx11a/retained-personal-export.zip",
                expires_at=rows["event"].ends_at)
            export_before = type(export).objects.filter(pk=export.pk).values().get()
    def inspect(response):
        if key == "register_bulk":
            assert response.data == [{"id": rows["membership"].pk, "ok": True, "code": ""}]
        elif key == "ask_changes":
            request.refresh_from_db()
            assert (request.state, request.changes_rounds) == ("changes_requested", 1)
        elif key == "public_plans":
            assert response.data["id"] == rows["plan"].pk
        elif key == "self_export":
            assert [str(row["id"]) for row in response.data["results"]] == [str(export.pk)]
        elif key == "unit_scoped_staff":
            assert response.data["membership_id"] == membership.pk
            assert response.data["unit"]["id"] == rows["unit"].pk
        elif key == "broadcasts":
            assert [row["id"] for row in response.data["plans"]] == [rows["plan"].pk]
    # 481/494: scoped browser rows conceal absent standing. Native staff
    # credentials retain the selection refusal (494), without rebinding the grant.
    foreign_pair = (403, "permission_denied") if native else (404, "not_found")
    missing = {**kwargs, "makerspace_id": 2147483647} if "makerspace_id" in kwargs else {
        **kwargs, "makerspace_slug": "missing-cx11a-space"}
    def observe(enabled, switched):
        if key not in {"public_plans", "join_funnel"}:
            return
        from django.core.cache import cache
        from django.urls import reverse
        from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
        from tests.modules.switch_matrix_object_helpers import response_pair
        cache.clear()
        # Public plans have no standing restriction. The join utility scopes the
        # source to the caller; an unrelated active person cannot read this pass.
        probe = foreign if key == "public_plans" else unrelated
        with no_domain_writes():
            response = probe.get(reverse(names[key], kwargs=kwargs), body)
        expected = (200, None) if key == "public_plans" else (404, "source_not_found")
        if not enabled:
            expected = (404, "feature_disabled" if "." in switched else "module_disabled")
        if key == "join_funnel":  # nothing of theirs is here, so the space answers like a missing one
            expected = (404, "not_found")
        assert response_pair(response) == expected
        if enabled and key == "public_plans":
            assert response.data["id"] == rows["plan"].pk
    if key == "join_funnel":
        from tests.events.ticketing_helpers import account
        unrelated = member_client(account("cx11a-unrelated-prefill"), native)
    prerequisites = (("member_accounts", (404, "module_disabled")),) if key in {"self_service", "self_export"} else ()
    if key == "broadcasts":
        prerequisites += (("notifications", (404, "module_disabled")),)
    http_cycle(space, client, "membership." + key, names[key], kwargs,
        method=method, body=body, inspect=inspect,
        foreign=foreign if key not in {"public_plans", "join_funnel"} else None,
        foreign_pair=foreign_pair, missing_kwargs=missing, observe=observe,
        missing_pair=(403, "permission_denied") if native and key not in {
            "public_plans", "self_service", "self_export", "join_funnel"} else (404, "not_found"),
        extra_switches=(("membership", (404, "module_disabled")), *prerequisites))
    if key == "self_export":
        assert type(export).objects.filter(pk=export.pk).values().get() == export_before
