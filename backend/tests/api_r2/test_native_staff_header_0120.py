"""Native staff header end to end (decision 353, MOB-STAFF): matching space passes the gate, any mismatch is 403.

The grant is fixed to one makerspace and every staff request carries `X-Makerspace-Id`. Matching routes
must reach their intended handler; mismatches must return the exact makerspace-gate refusal.
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.mfa_policy import restore_proof
from apps.accounts.tokens import SpaceWorksAccessToken, SpaceWorksRefreshToken
from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from apps.bookings.models import BookingSpaceStaffGrant
from apps.events import services_staff_grants
from apps.events.models import Event, EventStaffGrant
from apps.events.hackathons.admission_models import HackathonConfig
from tests.accounts.account_factories import make_membership, make_staff
from tests.accounts.native_helpers_m1d import attested_login, attested_staff_login
from tests.return_helpers import make_space, make_user

pytestmark = pytest.mark.django_db
PASSWORD = "strong-device-password"
MISMATCH = "Makerspace target does not match the selected makerspace."
CONTEXT_MISMATCH = "Account context does not match this makerspace."
UNRESOLVED = "Makerspace target could not be resolved."
STAFF_ROLE = "A staff role in this makerspace is required."
FIXED_TENANT = "Staff makerspace selection is fixed to the grant tenant."


def bearer(access):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return client


def make_event(space):
    start = timezone.now() + timedelta(hours=1)
    event = Event.objects.create(makerspace=space, title="Native event", starts_at=start, ends_at=start + timedelta(hours=1))
    HackathonConfig.objects.create(event=event, enabled=True)
    return event


def assert_gate_refusal(response, detail):
    assert response.status_code == 403
    assert response.data["code"] == "permission_denied"
    assert response.data["detail"] == detail


@pytest.fixture
def staff_login(settings, monkeypatch):
    own, other = make_space("mobstaff-own"), make_space("mobstaff-other")
    for space in (own, other):
        space.enabled_modules = sorted(set(space.enabled_modules or []) | {"events", "email", "notifications", "telegram"})
        space.enabled_features = sorted(set(space.enabled_features or []) | {
            "events.hackathons", "events.broadcasts", "events.broadcast_templates", "events.space_insights",
        })
        space.save(update_fields=["enabled_modules", "enabled_features"])
    user = make_staff(own, username="mobstaff-manager", password=PASSWORD, email="mobstaff@example.test")
    login, _ = attested_staff_login(APIClient(), user, settings, monkeypatch)
    return login.data["access"], user, own, other


@pytest.fixture
def phone(staff_login):
    access, _user, own, other = staff_login
    return bearer(access), own, other


def call(client, space, method, path, **kwargs):
    return getattr(client, method)(path, HTTP_X_MAKERSPACE_ID=str(space.pk), **kwargs)


PROGRAMME_PATHS = (
    "/api/v1/admin/events/{pk}/tracks/",
    "/api/v1/admin/events/{pk}/judging-rounds/",
    "/api/v1/admin/events/{pk}/gallery/",
    "/api/v1/admin/events/{pk}/teams/",
    "/api/v1/admin/events/{pk}/broadcast-templates/",
)


@pytest.mark.parametrize("template", PROGRAMME_PATHS)
def test_event_programme_route_checks_the_events_space_against_the_header(phone, template):
    client, own, other = phone
    mine, theirs = make_event(own), make_event(other)
    admitted = call(client, own, "get", template.format(pk=mine.pk))
    assert admitted.status_code == 200
    if template.endswith("gallery/"):
        assert admitted.data == {"id": None, "version": 0, "result_revision_id": None, "entries": []}
    elif template.endswith("broadcast-templates/"):
        assert [row["key"] for row in admitted.data] == [
            "welcome", "week_before", "day_before", "doors_open", "logistics", "schedule", "time_change",
            "waitlist", "reviewing", "thanks", "missed_you", "feedback", "next_steps",
        ]
    else:
        empty = {"count": 0, "next": None, "previous": None, "results": []}
        if template.endswith("judging-rounds/"):  # also names the event's judges, none here
            empty["judges"] = []
        assert admitted.data == empty
    # Decision 625: an event id in the path is an object lookup, so a foreign event and a missing one
    # answer byte-identically (the fixed-tenant wording would reveal that the other tenant's id exists).
    mismatch = call(client, own, "get", template.format(pk=theirs.pk))
    missing = call(client, own, "get", template.format(pk=987654))
    assert_gate_refusal(mismatch, STAFF_ROLE)
    assert_gate_refusal(missing, STAFF_ROLE)
    assert mismatch.content == missing.content


@pytest.mark.parametrize("endpoint", ("loans", "guest-passes", "eligible-members"))
def test_event_staff_lists_match_browser_access_and_enforce_the_native_tenant(staff_login, endpoint):
    access, user, own, other = staff_login
    client = bearer(access)
    user.refresh_from_db()
    restore_proof(user, SpaceWorksAccessToken(access))
    browser = bearer(SpaceWorksRefreshToken.for_user(user).access_token)

    mine, theirs = make_event(own), make_event(other)
    path = f"/api/v1/admin/events/{mine.pk}/{endpoint}/"
    web_response = browser.get(path)
    native_response = call(client, own, "get", path)
    assert native_response.status_code == web_response.status_code == 200
    assert native_response.data == web_response.data

    assert_gate_refusal(call(client, other, "get", path), FIXED_TENANT)
    foreign = call(client, own, "get", f"/api/v1/admin/events/{theirs.pk}/{endpoint}/")
    missing = call(client, own, "get", f"/api/v1/admin/events/987654/{endpoint}/")
    assert_gate_refusal(foreign, STAFF_ROLE)
    assert_gate_refusal(missing, STAFF_ROLE)
    assert foreign.content == missing.content


def test_event_image_and_insights_resolve_their_space(phone):
    client, own, other = phone
    mine, theirs = make_event(own), make_event(other)
    cleared = call(client, own, "delete", f"/api/v1/admin/events/{mine.pk}/image")
    assert cleared.status_code == 200
    assert cleared.data["id"] == mine.pk
    assert cleared.data["image_url"] is None
    mine.refresh_from_db()
    assert mine.image_key == ""
    foreign_image = call(client, own, "delete", f"/api/v1/admin/events/{theirs.pk}/image")
    missing_image = call(client, own, "delete", "/api/v1/admin/events/987654/image")
    assert_gate_refusal(foreign_image, STAFF_ROLE)
    assert_gate_refusal(missing_image, STAFF_ROLE)
    assert foreign_image.content == missing_image.content
    # A makerspace named in the query is visible in the request itself: the context-mismatch text stays.
    assert_gate_refusal(call(client, own, "get", f"/api/v1/admin/events/insights/?makerspace={other.pk}"), CONTEXT_MISMATCH)
    insights = call(client, own, "get", f"/api/v1/admin/events/insights/?makerspace={own.pk}")
    assert insights.status_code == 200
    assert insights.data == {"window_days": 180, "k": 10, "top_events": [],
                             "returning": {"suppressed": True, "attendees": None, "returning_percent": None}}
    # A query listing must name the selected space explicitly.
    assert_gate_refusal(call(client, own, "get", "/api/v1/admin/events/insights/"),
                        "This listing requires its makerspace query parameter to match the selection.")


def test_api_client_by_id_matches_the_selected_space_and_a_global_client_is_refused(phone):
    client, own, other = phone
    owned = ApiClient.objects.create(label="own", client_id="ck_mobstaff_own", secret_encrypted=b"x", makerspace=own)
    foreign = ApiClient.objects.create(label="foreign", client_id="ck_mobstaff_other", secret_encrypted=b"x", makerspace=other)
    global_client = ApiClient.objects.create(label="global", client_id="ck_mobstaff_global", secret_encrypted=b"x")
    detail = call(client, own, "get", f"/api/v1/admin/api-clients/{owned.pk}")
    assert detail.status_code == 200
    assert {key: detail.data[key] for key in ("id", "label", "client_id", "makerspace")} == {
        "id": owned.pk, "label": "own", "client_id": "ck_mobstaff_own", "makerspace": own.pk,
    }
    # Decision 625: foreign, global-owner and missing client ids all answer the same body.
    missing = call(client, own, "get", "/api/v1/admin/api-clients/987654")
    assert_gate_refusal(missing, STAFF_ROLE)
    for pk in (foreign.pk, global_client.pk):
        refused = call(client, own, "get", f"/api/v1/admin/api-clients/{pk}")
        assert_gate_refusal(refused, STAFF_ROLE)
        assert refused.content == missing.content
    rotate = call(client, own, "post", f"/api/v1/admin/api-clients/{foreign.pk}/rotate-secret")
    assert_gate_refusal(rotate, STAFF_ROLE)
    assert rotate.content == call(client, own, "post", "/api/v1/admin/api-clients/987654/rotate-secret").content


def test_path_visible_makerspace_mismatch_keeps_the_context_text_and_objects_never_derive_it(phone):
    client, own, other = phone
    # The makerspace id is in the PATH: the caller can already see the mismatch, so it is named.
    path_visible = call(client, own, "get", f"/api/v1/admin/makerspace/{other.pk}/api-clients")
    assert_gate_refusal(path_visible, CONTEXT_MISMATCH)
    # Foreign == missing for an object route, and never the context-mismatch wording.
    foreign_event = call(client, own, "get", f"/api/v1/admin/events/{make_event(other).pk}/teams/")
    missing_event = call(client, own, "get", "/api/v1/admin/events/987654/teams/")
    assert foreign_event.content == missing_event.content
    assert foreign_event.data["detail"] != CONTEXT_MISMATCH


def test_telegram_test_alert_takes_its_space_from_the_body(phone, monkeypatch, settings):
    client, own, other = phone
    settings.TELEGRAM_BOT_TOKEN = "fixture-bot-token"
    own.telegram_group_chat_id = "-12345"
    own.save(update_fields=["telegram_group_chat_id"])
    sends = []
    monkeypatch.setattr("apps.integrations.views.send_message", lambda space, message: sends.append((space.pk, message)) or True)
    refused = call(client, own, "post", "/api/v1/integrations/telegram/test-alert", data={"makerspace_id": other.pk}, format="json")
    assert_gate_refusal(refused, CONTEXT_MISMATCH)
    assert sends == []
    admitted = call(client, own, "post", "/api/v1/integrations/telegram/test-alert",
                    data={"makerspace_id": own.pk, "message": "Native header test"}, format="json")
    assert admitted.status_code == 200
    assert admitted.data == {"delivered": True}
    assert sends == [(own.pk, "Native header test")]


def test_space_neutral_routes_accept_the_header_and_bulk_rows_stay_authorised_one_by_one(phone):
    client, own, other = phone
    listing = call(client, own, "get", "/api/v1/admin/makerspaces")
    assert listing.status_code == 200
    rows = listing.data if isinstance(listing.data, list) else listing.data["results"]
    assert {row["id"] for row in rows} == {own.pk}  # the grant's one space, never the others
    hosts = call(client, own, "get", "/api/v1/admin/events/host-options/")
    assert hosts.status_code == 200
    assert hosts.data == [{"id": own.pk, "name": own.name, "slug": own.slug}]
    for kind in ("requests/accept", "bookings/approve", "event-registrations/approve"):
        response = call(client, own, "post", f"/api/v1/admin/bulk/{kind}", data={"ids": [987654]}, format="json")
        assert response.status_code == 409
        assert response.data == {"code": "bulk_failed", "detail": "Nothing was changed: one item could not be decided.",
                                 "failed_id": 987654, "cause": "not_found"}


@pytest.mark.parametrize("path", (
    "/api/v1/admin/organizations/",
    "/api/v1/admin/organizations/directory/",
    "/api/v1/admin/organizations/7/",
    "/api/v1/admin/organizations/7/memberships/",
    "/api/v1/admin/organizations/7/events/insights/",
    "/api/v1/admin/organized-events/attendance/",
    "/api/v1/admin/space-pack-profiles",
    "/api/v1/admin/machine-service-report",
    "/api/v1/admin/reports/catalog",
    "/api/v1/admin/users/7/restrict",
))
def test_web_only_staff_routes_are_refused_for_a_native_staff_grant(phone, path):
    client, own, _other = phone
    method = "post" if path.endswith("restrict") else "get"
    response = call(client, own, method, path)
    assert_gate_refusal(response, UNRESOLVED)


def test_native_member_grant_can_redeem_an_event_staff_invite_but_not_a_booking_one(settings, monkeypatch):
    space = make_space("mobstaff-redeem")
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"events"})
    space.save(update_fields=["enabled_modules"])
    manager = make_staff(space, username="mobstaff-inviter")
    event = make_event(space)
    invite, token = services_staff_grants.create_invite(event, actor=manager, permissions=["check_in"])
    user = make_user("mobstaff-redeemer", password=PASSWORD)
    make_membership(user, space)
    login, _ = attested_login(APIClient(), user, settings, monkeypatch)
    assert login.status_code == 200
    client = bearer(login.data["access"])
    verified = client.post("/api/v1/auth/reauth", data={"password": PASSWORD}, format="json")
    assert verified.status_code == 200
    assert verified.data == {"verified": True, "expires_in": 600}
    redeemed = client.post("/api/v1/admin/event-staff-invites/redeem/", data={"token": token}, format="json")
    assert redeemed.status_code == 200
    grant = EventStaffGrant.objects.get(makerspace=space)
    assert {key: redeemed.data[key] for key in ("id", "makerspace", "event", "series", "user", "permissions")} == {
        "id": grant.pk, "makerspace": space.pk, "event": event.pk, "series": None,
        "user": user.pk, "permissions": ["check_in"],
    }
    assert (grant.event_id, grant.series_id, grant.user_id, grant.granted_by_id, grant.permissions) == (
        event.pk, None, user.pk, manager.pk, ["check_in"],
    )
    invite.refresh_from_db()
    assert invite.redeemed_by_id == user.pk
    assert invite.redeemed_at is not None
    audit = AuditLog.objects.get(makerspace=space, action="event.staff_grant_invite_redeemed")
    assert (audit.actor_id, audit.target_type, audit.target_id, audit.meta) == (
        user.pk, invite._meta.label_lower, str(invite.pk), {"permissions": ["check_in"]},
    )
    created = AuditLog.objects.get(makerspace=space, action="event.staff_grant_created")
    assert (created.actor_id, created.target_type, created.target_id, created.meta) == (
        user.pk, grant._meta.label_lower, str(grant.pk), {"permissions": ["check_in"]},
    )
    booking = client.post("/api/v1/admin/booking-staff-invites/redeem/", data={"token": token}, format="json")
    assert_gate_refusal(booking, "Native member sessions cannot use delegated authority.")
    assert not BookingSpaceStaffGrant.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(makerspace=space, action__in=[
        "booking.staff_grant_created", "booking.staff_grant_invite_redeemed",
    ]).exists()
