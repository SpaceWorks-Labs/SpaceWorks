"""Downgrades at the actual shared admission cannot create keys or contact a broker."""
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events import services_capabilities, services_staff_grants
from apps.events.certificates import lifecycle, preparation as certificate_preparation
from apps.events.models import EventStaffGrantInvite
from apps.events.models_certificates import EventAttendanceCertificate
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_event
from tests.events.preparation_helpers_r18_cx11a import block_all_preparation
from tests.events.programme.certificates.test_subjects_verification import certificate
from tests.events.test_certificate_preparation_boundary_r25_cx11a import encrypted, no_custody
from tests.modules.switch_matrix_helpers import live_space
from tests.modules.switch_matrix_object_helpers import client_for, response_pair, object_world
from tests.modules.test_switch_matrix_objects_ev_support import no_writes
from tests.modules.test_switch_matrix_objects_rest_additional_support import PASSWORD, reauthenticate
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def role(world, slug):
    assigned = world.space.roles.get(slug=slug)
    from apps.core.lock_order import makerspace_write_boundary

    with makerspace_write_boundary((world.space.pk,), role="write", pii_tenants=()):
        MakerspaceMembership.staff_tracks.filter(user=world.actor, makerspace=world.space).update(
            assigned_role=assigned, role=assigned.legacy_role)


def frozen(world):
    world.space.refresh_from_db()
    return domain_snapshot(), world.space.storage_bytes_used


def refuse_at_admission(monkeypatch, world, command, send, *, downgraded=None):
    original = services_capabilities.admit_capabilities
    snapshots, attempts = [], []

    def changed(target, key, **kwargs):
        if key != command:
            return original(target, key, **kwargs)
        if downgraded:
            downgraded()
        else:
            role(world, "inventory_manager")
        snapshots.append(frozen(world))
        with monkeypatch.context() as blocked:
            calls = block_all_preparation(blocked)
            def forbidden(*args, **kw):
                calls.append("recipient-key")
                raise AssertionError("Refused authority reached recipient preparation")
            blocked.setattr(certificate_preparation, "get_or_create_active_dek", forbidden)
            attempts.append(calls)
            with no_writes(http=True):
                return original(target, key, **kwargs)

    with monkeypatch.context() as timing:
        timing.setattr(services_capabilities, "admit_capabilities", changed)
        denied = send()
    assert response_pair(denied) == (403, "permission_denied"), denied.data
    assert len(snapshots) == 1 and attempts == [[]]
    assert frozen(world) == snapshots[0]
    no_custody(world)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
def test_reissue_repeats_full_manager_authority_at_recipient_preparation(settings, monkeypatch, native, cold):
    settings.PII_ENCRYPTION_ENABLED = False
    event, member, old = certificate()
    actor = make_staff(event.makerspace, username="r35-cert-manager", access_status="active")
    world = SimpleNamespace(space=event.makerspace, actor=actor, event=event)
    lifecycle.revoke(old, actor=actor, reason="staff_revoked")
    client = client_for(actor, world.space, native)
    def send():
        cache.clear()
        return client.post(reverse("admin-event-certificate-reissue", kwargs={"pk": old.pk}), {}, format="json")
    with encrypted(world, cold):
        refuse_at_admission(monkeypatch, world, "certificates.preparation.prepare_issuance", send)
        assert EventAttendanceCertificate.objects.filter(event=event).count() == 1
        role(world, "space_manager")
        result = send()
        assert response_pair(result) == (201, None), result.data
        assert list(EventAttendanceCertificate.objects.filter(event=event).order_by("revision")
            .values_list("revision", "status")) == [(1, "revoked"), (2, "pending")]
        assert AuditLog.objects.filter(makerspace=world.space, action="event.certificate_reissued").count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
@pytest.mark.parametrize("operation", ["create_invite", "update_permissions", "revoke_grant", "revoke_invite", "redeem_invite"])
def test_each_grant_writer_repeats_operation_authority_before_preparation(settings, monkeypatch, native, cold, operation):
    settings.PII_ENCRYPTION_ENABLED = False
    space = live_space("r35-grants", {"events", "member_accounts"})
    actor = make_staff(space, username="r35-grant-manager", access_status="active")
    receiver = make_staff(space, username="r35-grant-recipient", role_slug="inventory_manager", access_status="active")
    event = make_event(space)
    world = SimpleNamespace(space=space, actor=actor, event=event)
    invite, token = services_staff_grants.create_invite(event, actor=actor, permissions=["check_in"])
    grant = None
    if operation in {"update_permissions", "revoke_grant"}:
        grant = services_staff_grants.redeem_invite(token, actor=receiver)
    caller = receiver if operation == "redeem_invite" else actor
    if native:
        # Fix pass 41 (fixture, not product): staff grant writes require recent
        # re-authentication (RecentReauthenticationMixin, 12a375b5d). The browser client
        # carries a verified session; the native client proves it through the real step-up.
        caller.set_password(PASSWORD)
        caller.save(update_fields=["password"])
    client = client_for(caller, space, native)
    if native and operation == "redeem_invite":
        # #173 admits redemption on the person's member device, before staff step-up.
        from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
        client = member_client(caller, True)
    if native:
        reauthenticate(client, caller)
    routes = {
        "create_invite": ("admin-event-staff-invites", event.pk, "post", {"permissions": ["check_in"]}),
        "update_permissions": ("admin-event-staff-grant-detail", grant.pk if grant else 0, "patch", {"permissions": ["check_in"]}),
        "revoke_grant": ("admin-event-staff-grant-revoke", grant.pk if grant else 0, "post", {}),
        "revoke_invite": ("admin-event-staff-invite-revoke", invite.pk, "post", {}),
        "redeem_invite": ("event-staff-invite-redeem", None, "post", {"token": token}),
    }
    route, pk, method, data = routes[operation]
    def send():
        cache.clear()
        return getattr(client, method)(reverse(route, kwargs={"pk": pk} if pk else {}), data, format="json")
    with encrypted(world, cold):
        refuse_at_admission(monkeypatch, world, "services_staff_grants." + operation, send)
        role(world, "space_manager")
        before = EventStaffGrantInvite.objects.filter(event=event).count()
        action = {"create_invite": "event.staff_grant_invited", "update_permissions": "event.staff_grant_updated",
            "revoke_grant": "event.staff_grant_manual_revoked", "revoke_invite": "event.staff_grant_invite_revoked",
            "redeem_invite": "event.staff_grant_invite_redeemed"}[operation]
        audits = AuditLog.objects.filter(makerspace=space, action=action).count()
        result = send()
        assert response_pair(result) == (201 if operation == "create_invite" else 200, None), result.data
        assert AuditLog.objects.filter(makerspace=space, action=action).count() == audits + 1
        if operation == "create_invite":
            assert EventStaffGrantInvite.objects.filter(event=event).count() == before + 1
        elif operation == "redeem_invite":
            invite.refresh_from_db()
            assert invite.redeemed_by_id == receiver.pk and invite.redeemed_at is not None
        elif operation == "revoke_invite":
            invite.refresh_from_db()
            assert invite.revoked_at is not None
        elif operation == "revoke_grant":
            from apps.events.contributions.models_roles import EventGrantEntitlement
            assert not EventGrantEntitlement.objects.filter(grant=grant, source_kind="manual", revoked_at__isnull=True).exists()
        else:
            grant.refresh_from_db()
            assert grant.permissions == ["check_in"]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
@pytest.mark.parametrize("operation", ["website", "clone"])
def test_website_and_clone_repeat_source_authority_at_independent_admission(settings, monkeypatch, native, cold, operation):
    settings.PII_ENCRYPTION_ENABLED = False
    space, client, objects = object_world(native)
    actor = MakerspaceMembership.staff_tracks.get(makerspace=space, assigned_role__slug="space_manager").user
    world = SimpleNamespace(space=space, actor=actor, event=objects["event"])
    # Keep independent event standing after tenant authority is removed: website
    # must recheck edit/publish and clone must also recheck tenant management.
    invite, token = services_staff_grants.create_invite(world.event, actor=actor,
        permissions=["check_in" if operation == "website" else "edit_details"])
    services_staff_grants.redeem_invite(token, actor=actor)
    route = "admin-event-website-content" if operation == "website" else "admin-event-duplicate"
    data = {"revision": 1, "sections": [], "sessions": []} if operation == "website" else {}
    def send():
        cache.clear()
        return getattr(client, "put" if operation == "website" else "post")(
            reverse(route, kwargs={"pk": world.event.pk}), data, format="json")
    with encrypted(world, cold):
        refuse_at_admission(monkeypatch, world,
            "website_preparation.wrapped" if operation == "website" else "clone_preparation.prepare", send)
        role(world, "space_manager")
        from apps.events.models import Event
        before = Event.objects.filter(makerspace=space).count()
        result = send()
        assert response_pair(result) == (200 if operation == "website" else 201, None), result.data
        assert Event.objects.filter(makerspace=space).count() == before + int(operation == "clone")
        if operation == "website":
            page = objects["event_page"]
            page.refresh_from_db()
            assert page.revision == 2
            assert AuditLog.objects.filter(makerspace=space, action="event.website_saved").count() == 1
        else:
            assert AuditLog.objects.filter(makerspace=space, action="event.duplicated").count() == 1
