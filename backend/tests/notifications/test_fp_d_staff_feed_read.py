import sys

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines.models import Machine, MachineServiceRequest, MachineType, ServiceBucket
from apps.notifications import legacy_feed_scope
from apps.notifications.models import Notification
from apps.space_controls.models import SpaceControlState
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_member, make_space
from tests.test_notifications import enable_notifications, read_all_url, read_url

pytestmark = pytest.mark.django_db


@pytest.fixture
def world():
    space = make_space("fp-d-feed")
    enable_notifications(space)
    staff = make_member("fp-d-feed-manager", space)
    return space, staff, authenticated_client(staff)


def test_mark_read_twice_preserves_the_first_timestamp_and_audit(world):
    space, staff, client = world
    row = Notification.objects.create(makerspace=space, title="Staff alert")
    first = client.post(read_url(space, row))
    assert (first.status_code, first.data.get("code")) == (200, None)
    assert first.data["read_at"] is not None
    replay = client.post(read_url(space, row))
    assert (replay.status_code, replay.data.get("code")) == (200, None)
    assert replay.data == first.data
    assert AuditLog.objects.filter(
        makerspace=space, actor=staff, action="notification.read", target_id=str(row.pk),
    ).count() == 1


def test_mark_read_refuses_a_notification_from_another_space(world):
    space, _, client = world
    other = make_space("fp-d-feed-other")
    enable_notifications(other)
    row = Notification.objects.create(makerspace=other, title="Private staff alert")
    refused = client.post(read_url(space, row))
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    row.refresh_from_db()
    assert row.read_at is None
    assert not AuditLog.objects.filter(action="notification.read", target_id=str(row.pk)).exists()


def test_mark_all_read_twice_only_audits_the_rows_actually_changed(world):
    space, staff, client = world
    Notification.objects.create(makerspace=space, title="Staff alert")
    first = client.post(read_all_url(space))
    assert (first.status_code, first.data) == (200, {"updated": 1})
    replay = client.post(read_all_url(space))
    assert (replay.status_code, replay.data) == (200, {"updated": 0})
    assert AuditLog.objects.filter(makerspace=space, actor=staff, action="notification.read_all").count() == 1


def test_mark_all_read_keeps_out_of_scope_service_notices_unread(world, monkeypatch):
    space, requester, _ = world

    def service_request(kind):
        machine_type = MachineType.objects.create(makerspace=space, slug=kind, name=kind)
        machine = Machine.objects.create(makerspace=space, machine_type=machine_type, name=kind)
        bucket = ServiceBucket.objects.create(machine=machine, name="Service")
        return MachineServiceRequest.objects.create(
            makerspace=space, requester=requester, bucket=bucket, assigned_machine=machine, title="Service job",
        )

    def service_notice(job):
        return Notification.objects.create(
            makerspace=space, event="machine_service.accepted", title="Service job accepted",
            url_path=f"/admin/machine-service/requests/{job.pk}",
        )

    own_job = service_request("laser")
    other_job = service_request("printer")
    staff = staff_account(
        space, "fp-d-feed-scoped", "inventory_manager", "machine_manager",
        machine_types=[own_job.assigned_machine.machine_type],
    )
    visible = service_notice(own_job)
    hidden = service_notice(other_job)
    late = []

    # RBAC implies printing for Machine Managers. Exercise the provenance pass after the event-area filter.
    monkeypatch.setattr(legacy_feed_scope, "_machine_scoped",
                        lambda *_: sys._getframe(1).f_code.co_name == "scope_feed")
    in_machine_scope = legacy_feed_scope._in_machine_scope

    def scope_then_insert(actor, space_id, request_ids):
        allowed = in_machine_scope(actor, space_id, request_ids)
        assert allowed == {own_job.pk}
        late.append(service_notice(other_job))
        return allowed

    monkeypatch.setattr(legacy_feed_scope, "_in_machine_scope", scope_then_insert)
    response = authenticated_client(staff).post(read_all_url(space))

    assert (response.status_code, response.data) == (200, {"updated": 1})
    assert len(late) == 1
    for row in (visible, hidden, late[0]):
        row.refresh_from_db()
    assert visible.read_at is not None
    assert hidden.read_at is None
    assert late[0].read_at is None
    assert AuditLog.objects.get(makerspace=space, actor=staff, action="notification.read_all").meta == {"updated": 1}


def test_mark_read_and_mark_all_respect_the_tenant_write_gate(world):
    space, staff, client = world
    row = Notification.objects.create(makerspace=space, title="Staff alert")
    SpaceControlState.objects.create(
        makerspace=space, read_only_at=timezone.now(), read_only_source=SpaceControlState.ReadOnlySource.MANUAL,
    )
    for url in (read_url(space, row), read_all_url(space)):
        refused = client.post(url)
        assert (refused.status_code, refused.json().get("code")) == (423, "space_read_only")
    row.refresh_from_db()
    assert row.read_at is None
    assert not AuditLog.objects.filter(
        makerspace=space, actor=staff, action__in=["notification.read", "notification.read_all"],
    ).exists()
