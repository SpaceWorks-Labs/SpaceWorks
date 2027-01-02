"""Manual revocation changes one source once, including two live HTTP callers."""
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.db import close_old_connections, connection, connections
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events import services_staff_grants
from apps.events.contributions import grant_sources
from apps.events.contributions.models_roles import EventGrantEntitlement, EventRoleAssignment, EventRolePosting
from apps.events.contributions.models_shifts import EventShift, EventShiftSignup
from apps.events.models import EventStaffGrant
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_event
from tests.modules.switch_matrix_helpers import live_space
from tests.modules.switch_matrix_object_helpers import client_for as _client_for, response_pair
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def client_for(actor, space, native):
    """The revoke route needs a recent reauthentication (RecentReauthenticationMixin); the matrix helper's
    native device session carries none, so stamp one for its refresh family exactly as a verified step-up would."""
    client = _client_for(actor, space, native)
    if native:
        from apps.accounts.models_reauthentication import ReauthenticationSession
        from apps.accounts.models_devices import DeviceRefreshFamily
        from apps.accounts.reauthentication import versions
        user = User.objects.get(pk=actor.pk)
        for family in DeviceRefreshFamily.objects.filter(user=user, revoked_at__isnull=True):
            ReauthenticationSession.objects.update_or_create(session_id="device:" + str(family.pk), defaults={
                "user": user, "surface": "member", "auth_time": timezone.now(), **versions(user)})
    return client


@pytest.fixture
def grants(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space = live_space("r36-revocation", {"events", "member_accounts"}, features=["events.volunteering"])
    actor = make_staff(space, username="r36-manager")
    owner = make_staff(space, username="r36-receiver", role_slug="inventory_manager")
    event, now = make_event(space), timezone.now()
    grant = EventStaffGrant.objects.create(event=event, makerspace=space, user=owner,
        granted_by=actor, permissions=["check_in", "publish_schedule"])
    manual = EventGrantEntitlement.objects.create(event=event, makerspace=space, grant=grant,
        source_kind="manual", permissions=["check_in"], created_by=actor)
    role = EventRoleAssignment.objects.create(event=event, makerspace=space, member=owner,
        role="volunteer", state="approved", approved_by=actor, delegated_permissions=["publish_schedule"])
    posting = EventRolePosting.objects.create(event=event, makerspace=space, role="volunteer",
        title="Desk", opens_at=now-timedelta(hours=1), closes_at=now+timedelta(hours=4))
    shift = EventShift.objects.create(event=event, makerspace=space, posting=posting, task="Desk",
        starts_at=now-timedelta(minutes=1), ends_at=now+timedelta(hours=1), signup_deadline=now-timedelta(minutes=2))
    signup = EventShiftSignup.objects.create(event=event, makerspace=space, shift=shift,
        assignment=role, member=owner, state="approved")
    derived = [EventGrantEntitlement.objects.create(event=event, makerspace=space, grant=grant,
        source_kind=kind, permissions=["publish_schedule"], created_by=actor, **source) for kind, source in (
            ("role", {"role_assignment": role}), ("shift", {"shift_signup": signup}))]
    return SimpleNamespace(space=space, actor=actor, grant=grant, manual=manual, derived=derived)


def snapshot(world):
    return (list(EventStaffGrant.objects.filter(pk=world.grant.pk).values()),
        list(EventGrantEntitlement.objects.filter(grant=world.grant).order_by("pk").values()),
        list(AuditLog.objects.filter(makerspace=world.space).order_by("pk").values()))


def assert_once(world, derived_before):
    world.grant.refresh_from_db()
    world.manual.refresh_from_db()
    assert world.manual.revoked_at is not None and world.manual.revoked_by_id == world.actor.pk
    assert world.grant.revoked_at is None and world.grant.permissions == ["publish_schedule"]
    assert list(EventGrantEntitlement.objects.filter(pk__in=[row.pk for row in world.derived])
        .order_by("pk").values()) == derived_before
    assert EventGrantEntitlement.objects.filter(grant=world.grant, source_kind="manual").count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.entitlement.revoked").count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.staff_grant_manual_revoked").count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_repeated_manual_revocation_never_attempts_another_write_but_keeps_live_gates(grants, native, monkeypatch):
    world = grants
    client = client_for(world.actor, world.space, native)
    url = reverse("admin-event-staff-grant-revoke", kwargs={"pk": world.grant.pk})
    derived = list(EventGrantEntitlement.objects.filter(pk__in=[row.pk for row in world.derived]).order_by("pk").values())
    first = client.post(url, {}, format="json")
    assert response_pair(first) == (200, None), first.data
    assert_once(world, derived)
    before = snapshot(world)
    def forbidden(*args, **kwargs):
        raise AssertionError("Authorized replay attempted to change manual sources or the grant union")
    monkeypatch.setattr(services_staff_grants, "manual_changed", forbidden)
    monkeypatch.setattr(grant_sources, "write_union", forbidden)
    for enabled in (True, False, True):
        switched = disable(world.space, "events") if not enabled else None
        cache.clear()
        with no_writes(http=True):
            result = client.post(url, {}, format="json")
        assert response_pair(result) == ((200, None) if enabled else (404, "module_disabled")), result.data
        assert snapshot(world) == before
        if switched:
            restore(world.space, *switched)
    assert_once(world, derived)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_concurrent_manual_revocations_commit_one_source_change_and_one_audit(grants, native):
    world, barrier = grants, Barrier(2)
    derived = list(EventGrantEntitlement.objects.filter(pk__in=[row.pk for row in world.derived]).order_by("pk").values())
    url = reverse("admin-event-staff-grant-revoke", kwargs={"pk": world.grant.pk})
    cache.clear()
    def revoke(_):
        close_old_connections()
        try:
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '10s'")
            client = client_for(User.objects.get(pk=world.actor.pk), world.space, native)
            barrier.wait(timeout=10)
            attempted = []
            tables = [EventStaffGrant._meta.db_table, EventGrantEntitlement._meta.db_table]
            def track(execute, sql, params, many, context):
                if sql.lstrip().split(None, 1)[0].upper() in {"INSERT", "UPDATE", "DELETE"} and any(
                        '"' + table + '"' in sql for table in tables):
                    attempted.append(sql)
                return execute(sql, params, many, context)
            with connection.execute_wrapper(track):
                result = client.post(url, {}, format="json")
            return response_pair(result), attempted
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(revoke, range(2), timeout=40))
    assert [pair for pair, _ in outcomes] == [(200, None), (200, None)]
    assert sorted(len(attempts) for _, attempts in outcomes) == [0, 2]
    assert_once(world, derived)
