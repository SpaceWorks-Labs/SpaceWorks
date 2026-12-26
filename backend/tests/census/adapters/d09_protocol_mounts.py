"""Real selectors and command bodies for D09 station and public mounts."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4


EVENT_STATIONS = {"event-check-in-station-sync", "event-check-in-station-badge-receipts"}
KIOSK_STATIONS = {"kiosk-station-command-online", "kiosk-replay-prepare", "kiosk-replay-execute"}


def protocol_inputs(name, method, world):
    if method == "POST" and name in EVENT_STATIONS | KIOSK_STATIONS:
        from django.test import override_settings
        from tests.accounts.mfa_helpers import _TEST_KEY

        with override_settings(API_CLIENT_ENC_KEY=_TEST_KEY, EVENT_STATION_PIN_PEPPER="d09-station-fixture-pepper-0123456789abcdef"):  # >= 32 bytes: backend/apps/makerspaces/station_security.py:peppered_material
            return event_station(name, world) if name in EVENT_STATIONS else kiosk_station(name, world)
    if (name, method) == ("admin-event-induction-grant", "POST"):
        return {"event_id": 1}, {}  # retired: answers 410 before any row is read (views_machine_induction.py)
    if (name, method) == ("public-id-programme-join", "POST"):
        return programme_join(world)
    if (name, method) == ("public-technician-opt-in", "POST"):
        return technician_opt_in(world)
    if (name, method) == ("auth-reset-password", "POST"):
        return {}, password_reset(world)
    if (name, method) == ("admin-platform-firebase-web-settings", "PATCH"):
        # 1290 sweep: supply a genuine P-256 public key and the matching fixture project;
        # backend/apps/integrations/firebase_web_config.py:24-42,51-68, backend/apps/integrations/models_push.py:27-31
        from apps.integrations.firebase_web_config import service_project
        from apps.integrations.models_push import PlatformPushSettings
        from tests.census.inv_lane_b_03_D07 import firebase_web_config, service_account_json

        config = firebase_web_config()
        push = PlatformPushSettings.load()
        push.set_fcm_service_account(service_account_json())
        push.save(update_fields=["fcm_service_account", "updated_at"])
        assert service_project(push) == config["project_id"]
        return {}, {"config": config}
    if (name, method) == ("admin-makerspace-security-lock", "PUT"):
        # 1290 sweep: bind the published staff-session setting and an integer floor; backend/apps/admin_api/views_security_settings.py:93-104, backend/apps/accounts/login_security_settings.py:70-74
        from apps.accounts.login_security_settings import STAFF_SESSION_MAX_HOURS

        return {"key": STAFF_SESSION_MAX_HOURS.key}, {"floor": 12, "note": "Census staff session floor"}
    return {}, {}


def event_station(name, world):
    # 1290 sweep: use a live event PIN credential and its own session-bound sync lease;
    # backend/apps/events/services_station.py:87-107,157-223, backend/apps/events/views_checkin_station.py:191-217,
    # backend/apps/events/views_station_badges.py:57-72
    from django.utils import timezone
    from apps.events.checkin_tokens import build_lease, read_lease
    from apps.events.services_station import resolve_session, rotate, start_session
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.events.checkin_helpers import make_event, make_member, register

    now = timezone.now()
    with boundary_tenant_write(world.space.pk):
        event = make_event(world.space, starts_at=now - timedelta(minutes=15), ends_at=now + timedelta(hours=1))
        registration = register(event, make_member(world.space, username="d09-station-attendee"))
        credential, pin = rotate(event, actor=world.actor)
        _, _, session, cookie, _ = start_session(credential.public_token, pin=pin)
    admitted, resolved, session_id = resolve_session(credential.public_token, cookie)
    assert (admitted.pk, resolved.pk, session_id) == (event.pk, credential.pk, session)
    receipt = {"registration_id": registration.pk, "operation_id": str(uuid4()), "stock": "cr80-landscape"}
    if name.endswith("badge-receipts"):
        body = {"receipts": [receipt]}
    else:
        claims, lease = build_lease(event, kind="station", session_id=session, station_version=credential.version)
        assert read_lease(lease) == claims
        body = {"lease_token": lease, "operations": [{"operation_id": str(uuid4()),
                "checkin_token": str(registration.checkin_token), "reported_occurred_at": now.isoformat()}],
                "badge_receipts": [receipt]}
    return {"public_token": credential.public_token}, body


def kiosk_station(name, world):
    # 1290 sweep: bind a handover terminal and the same prepared envelope on execute;
    # backend/apps/makerspaces/kiosk_station_services.py:62-77, backend/apps/hardware_requests/replay_views.py:98-132,
    # backend/apps/hardware_requests/kiosk_views.py:132-141
    from apps.hardware_requests.replay_prepare import prepare
    from apps.makerspaces import kiosk_station_services as stations, station_operator_leases as leases
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.hardware_requests.replay_helpers import envelope, identity, validated
    from tests.return_helpers import make_accepted_request, make_box

    with boundary_tenant_write(world.space.pk):
        station, credential, pin = stations.create_station(world.space, actor=world.actor, name="D09 handover desk",
                                                           kind="handover")
        _, _, session_id, _cookie, expires = stations.start_session(credential.public_token, pin=pin)
        lease, _ = leases.issue_lease(station=station, credential=credential, session_id=session_id,
                                      session_expires_at=expires, user=world.actor)
        request = make_accepted_request(world.space, world.objects["product"], 1)
        box = make_box(world.space)
        env = SimpleNamespace(station=station, credential=credential, lease=lease, user=world.actor,
                              request=request, box=box)
        wire = envelope(env)
        bindings = {"public_token": credential.public_token}
        if name == "kiosk-replay-execute":
            row = prepare(identity(env), validated(wire))
            assert (row["state"], str(row["client_command_id"])) == ("prepared", wire["client_command_id"])
            bindings["client_command_id"] = wire["client_command_id"]
    if name == "kiosk-station-command-online":
        wire = {field: wire[field] for field in ("version", "kind", "payload")}
    return bindings, wire


def programme_join(world):
    # 1290 sweep: both slugs identify the actual active programme on its owning organisation;
    # backend/apps/id_programmes/views_public.py:67-78, backend/apps/id_programmes/join.py:26-62
    from apps.id_programmes import join, services
    from apps.organizations.models import Organization, OrganizationMakerspace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d09_mounts import verified_actor

    actor = verified_actor(world)
    with boundary_tenant_write(world.space.pk):
        org = Organization.objects.create(name="D09 programme organisation", slug=f"org-{world.space.slug}",
                                          public_profile_enabled=True)
        OrganizationMakerspace.objects.create(organization=org, makerspace=world.space, relationship="owner")
        row = services.create(actor, org, world.space, {"name": "Census Programme"})
        services.update(actor, row, {"status": "active", "registration_open": True, "photo_mode": "none"})
    assert join.programme_by_slug(org.slug, row.slug).pk == row.pk
    return {"slug": org.slug, "programme_slug": row.slug}, {"answers": {}}


def technician_opt_in(world):
    # 1290 sweep: bind the real opt-in bearer and assert it resolves only the seeded contact;
    # backend/apps/maintenance/repairs/optin.py:30-44,63-87
    from apps.maintenance.repairs import optin, services_contacts
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    with boundary_tenant_write(world.space.pk):
        contact = services_contacts.create_contact(world.actor, world.space,
                                                   {"name": "Census technician", "phone": "+919876543210"})
        link = optin.create_link(world.actor, contact)
    token = link["telegram_start"].removeprefix("/start ")
    assert optin.contact_for_token(token).pk == contact.pk
    return {"token": token}, {"channels": ["sms"]}


def password_reset(world):
    # 1290 sweep: build one complete legacy reset alternative using its real Django token;
    # backend/apps/accounts/serializers_password_reset.py:49-74, backend/apps/accounts/views_password.py:217-274
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    from tests.census.adapters.d09_mounts import verified_actor

    actor = verified_actor(world)
    return {"uid": urlsafe_base64_encode(force_bytes(actor.pk)), "token": default_token_generator.make_token(actor),
            "new_password": "D09-Makerspace-Recovery!81"}
