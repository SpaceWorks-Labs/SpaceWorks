"""R16: return-window writers retain edit_details and the freshly locked account."""
from contextlib import contextmanager

import pytest
from django.http import Http404
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events import equipment_window, services_write_boundary
from apps.events.credentials import preparation as credentials
from apps.events.models import Event
from tests.events.staff_grant_helpers import grant_fixture, set_grant_permissions
from tests.events.manual_grant_fixture import create_manual_grant
from tests.events.ticketing_helpers import account
from tests.events.test_event_equipment_desk import _enable
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
ACTION = "event.equipment_return_window_changed"


def frozen(space):
    return (retained(space), list(Event.objects.filter(makerspace=space).order_by("pk").values()),
            list(AuditLog.objects.filter(makerspace=space).order_by("pk").values()))


def patch(client, space, event, hours=24):
    return client.patch(reverse("event-equipment-desk", kwargs={"makerspace_id": space.pk,
        "event_id": event.pk}), {"equipment_return_hours": hours}, format="json")


def assert_changed(space, event, actor):
    event.refresh_from_db()
    assert event.equipment_return_hours == 24
    rows = AuditLog.objects.filter(makerspace=space, action=ACTION)
    assert list(rows.values_list("actor_id", "target_id", "meta")) == [
        (actor.pk, str(event.pk), {"from_hours": None, "to_hours": 24})]


@pytest.mark.parametrize("change", [{"is_active": False}, {"access_status": "restricted"},
                                    {"access_status": "suspended"}])
def test_disabled_or_restricted_after_preparation_is_refused_before_event_update_or_audit(change, monkeypatch):
    space, _, actor, event, _ = grant_fixture(slug="r28-locked-account")
    _enable(space)
    client = client_for(actor, space, False)
    original, snapshots = credentials.prepare_event_credentials, []
    @contextmanager
    def changed(*args, **kwargs):
        with original(*args, **kwargs):
            User.objects.filter(pk=actor.pk).update(**change)
            snapshots.append(frozen(space))
            with no_writes(http=True):
                yield
    with monkeypatch.context() as timing:
        timing.setattr(credentials, "prepare_event_credentials", changed)
        # 494(1): the route carries the makerspace id and the actor is disabled/restricted by the time the
        # refusal is shaped, so it has no standing in the space: one canonical 404 not_found, no write.
        assert response_pair(patch(client, space, event)) == (404, "not_found")
    assert len(snapshots) == 1 and frozen(space) == snapshots[0]
    assert User.objects.filter(pk=actor.pk).values(*change).get() == change
    User.objects.filter(pk=actor.pk).update(is_active=True, access_status="active")
    assert response_pair(patch(client, space, event)) == (200, None)
    assert_changed(space, event, actor)


def test_active_actor_with_stale_privileged_fields_cannot_replace_the_locked_authority(monkeypatch):
    space, _, actor, event, grant = grant_fixture(slug="r28-locked-privilege")
    _enable(space)
    client = client_for(actor, space, False)
    original, lock = credentials.prepare_event_credentials, services_write_boundary.lock_authority
    snapshots, locked = [], []
    @contextmanager
    def downgraded(*args, **kwargs):
        with original(*args, **kwargs):
            set_grant_permissions(grant, ["manage_registrations"])
            snapshots.append(frozen(space))
            with no_writes(http=True):
                yield
    def fresh_authority(cached, target):
        # Model an obsolete privileged account snapshot without violating the
        # DB's prohibition on platform-to-person account conversion.
        cached.is_superuser, cached.role = True, User.Role.SUPERADMIN
        fresh = lock(cached, target)
        assert fresh is not cached and fresh.is_active and fresh.access_status == "active"
        assert (fresh.is_superuser, fresh.role) == (False, User.Role.REQUESTER)
        locked.append(fresh.pk)
        return fresh
    with monkeypatch.context() as timing:
        timing.setattr(credentials, "prepare_event_credentials", downgraded)
        timing.setattr(services_write_boundary, "lock_authority", fresh_authority)
        assert response_pair(patch(client, space, event)) == (404, "not_found")
    assert locked == [actor.pk] and len(snapshots) == 1
    assert frozen(space) == snapshots[0]
    set_grant_permissions(grant, ["edit_details"])
    assert response_pair(patch(client, space, event)) == (200, None)
    assert_changed(space, event, actor)


def test_edit_details_alone_can_set_return_window_and_planning_alone_cannot():
    space, manager, editor, event, grant = grant_fixture(slug="r28-equipment-permission")
    planner = account("r28-equipment-planner")
    planning_grant = create_manual_grant(makerspace=space, event=event, user=planner,
        granted_by=manager, permissions=["manage_registrations"])
    assert (grant.permissions, planning_grant.permissions) == (["edit_details"], ["manage_registrations"])
    _enable(space)
    client = client_for(editor, space, False)
    switch = disable(space, "events")
    before = frozen(space)
    with no_writes(http=True):
        # 494(1): with Events off the grant holder has no standing in the makerspace-addressed route, so the
        # answer is the same canonical 404 not_found as for any outsider (module_disabled is for members).
        assert response_pair(patch(client, space, event)) == (404, "not_found")
    assert frozen(space) == before
    restore(space, *switch)
    updated = patch(client, space, event)
    assert response_pair(updated) == (200, None)
    assert updated.data == {"equipment_return_hours": 24}
    assert_changed(space, event, editor)
    before = frozen(space)
    # A grant holder with no makerspace STAFF standing is refused by deny_local (593/733) with the plain Http404 a
    # missing object raises; only an actor with staff standing gets the typed 403.
    with no_writes(), pytest.raises(Http404):
        equipment_window.set_return_hours(planner, event, 48)
    assert frozen(space) == before
