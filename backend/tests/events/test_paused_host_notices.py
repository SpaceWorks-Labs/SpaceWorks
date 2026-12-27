"""A suspended host keeps its partners' event notices waiting; it does not drop them (database-free)."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events import notification_sources, paused_host
from apps.events.models import Event
from apps.integrations import notification_cutover, notification_tasks
from apps.integrations.models_contract import NotificationEnvelope
from apps.tenant_migration import gate_runtime
from apps.tenant_rls import context

HOUR = timedelta(hours=1)


class _Query(SimpleNamespace):
    def filter(self, **kwargs):
        return self

    def select_related(self, *args):
        return self

    def first(self):
        return self.row

    def update(self, **values):
        self.updates.append(values)


@pytest.fixture
def world(monkeypatch):
    space = SimpleNamespace(lifecycle_state="suspended", archived_at=None)
    event = SimpleNamespace(makerspace=space, starts_at=timezone.now() + HOUR)
    envelope = SimpleNamespace(pk=1, makerspace_id=2, context={"event_id": 3}, routing_snapshot={},
                               available_at=None, source_kind="events.lifecycle", event="published")
    w = SimpleNamespace(space=space, event=event, envelope=envelope, sent=[], dropped=[], updates=[])
    monkeypatch.setattr(Event, "objects", _Query(row=event, updates=[]))
    monkeypatch.setattr(NotificationEnvelope, "objects", _Query(row=envelope, updates=w.updates))
    for name in ("capability_context", "tenant_context"):
        monkeypatch.setattr(context, name, lambda *a, **k: nullcontext())
    monkeypatch.setattr(notification_cutover, "boundary", lambda *a, **k: nullcontext())
    monkeypatch.setattr(notification_cutover, "sending_allowed", lambda: True)
    monkeypatch.setattr(gate_runtime, "http_boundary_tenant_write", lambda space_id: nullcontext())
    monkeypatch.setattr(notification_sources, "_drop", w.dropped.append)
    monkeypatch.setattr(notification_sources, "deliver_addressed", lambda envelope, send: w.sent.append(envelope.pk))
    return w


def test_a_suspended_host_keeps_the_notice_waiting(world):
    notification_tasks.deliver_envelope.run(1)
    assert not world.sent and not world.dropped
    update, = world.updates
    assert update["available_at"] > timezone.now() and update["routing_snapshot"][paused_host.HELD]


@pytest.mark.parametrize("started,event,sent", [
    (False, "published", True), (True, "published", False), (True, "cancelled", True)])
def test_after_the_pause_only_what_is_still_true_goes(world, started, event, sent):
    world.space.lifecycle_state, world.envelope.event = "active", event
    world.envelope.routing_snapshot = {paused_host.HELD: True}
    world.event.starts_at = timezone.now() + (-HOUR if started else HOUR)
    notification_tasks.deliver_envelope.run(1)
    assert (bool(world.sent), bool(world.dropped)) == (sent, not sent)


def test_an_archived_host_is_left_to_the_ordinary_check(world):
    world.space.archived_at = timezone.now()
    assert not paused_host.hold(world.envelope) and not world.updates


def test_a_mail_retry_waits_and_uses_no_attempt(world):
    log = SimpleNamespace(source_kind="notification.envelope", source_id=1, makerspace_id=2)
    assert paused_host.mail_waits(log)
    world.space.lifecycle_state = "active"
    assert not paused_host.mail_waits(log)
