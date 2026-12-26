"""The space is never held while a browser push is on its way, and no push is sent twice."""
import logging
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from django.core.cache import cache

from apps.notifications import browser_alerts, models_browser_alerts

deliver = browser_alerts.deliver_browser_alert.run  # the task body; the task gate around it reads the database


class Rows(list):
    def filter(self, pk=None, **_k):
        return Rows(row for row in self if pk is None or row.pk == pk)

    def order_by(self, *_a):
        return self

    def select_for_update(self):
        return self

    def first(self):
        return self[0] if self else None


@pytest.fixture
def world(monkeypatch):
    cache.clear()
    state = SimpleNamespace(gate=0, closed=False, pushes=[], saved=[], on_push=lambda: None)
    rows = Rows(SimpleNamespace(pk=pk, failures=0, last_sent_at=None, revoked_at=None,
                                save=lambda pk=pk, **_k: state.saved.append(pk)) for pk in (1, 2))

    @contextmanager
    def tenant_write(_pk):
        if state.closed:
            raise RuntimeError("space is being moved")
        state.gate += 1
        try:
            yield
        finally:
            state.gate -= 1

    def post(subscription, _payload):
        state.pushes.append((subscription.pk, state.gate))
        state.on_push()
        return 201

    monkeypatch.setattr("apps.tenant_migration.gate_runtime.tenant_write", tenant_write)
    # No database here: the task gate's recovery check is not what is under test.
    monkeypatch.setattr("apps.tenant_migration.task_gate._require_normal_recovery_mode", lambda: None)
    monkeypatch.setattr(browser_alerts, "lock_makerspaces", lambda *_a, **_k: None)
    monkeypatch.setattr(browser_alerts, "_post", post)
    if hasattr(browser_alerts, "is_dead"):
        monkeypatch.setattr(browser_alerts, "is_dead", lambda _row: False)
    monkeypatch.setattr(browser_alerts, "configured", lambda: True)
    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda *_a: True)
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *_a: True)
    monkeypatch.setattr(models_browser_alerts, "BrowserAlertSubscription", SimpleNamespace(objects=rows))
    notice = SimpleNamespace(pk=50, makerspace_id=4, makerspace=SimpleNamespace(pk=4), user_id=3, title="Loan",
                             summary="", link="/", event_key="k")
    from apps.notifications.models_inbox import NotificationInboxRow
    monkeypatch.setattr(NotificationInboxRow, "objects",
                        SimpleNamespace(select_related=lambda *_a: Rows([notice])))
    yield state
    cache.clear()


def test_every_push_leaves_without_the_space_and_a_second_run_sends_nothing(world):
    assert deliver(50) == 2
    assert world.pushes == [(1, 0), (2, 0)] and world.saved == [1, 2]
    assert deliver(50) == 0
    assert len(world.pushes) == 2


def test_a_space_that_closes_during_a_push_is_logged_and_gets_no_further_push(world, caplog):
    world.on_push = lambda: setattr(world, "closed", True)
    with caplog.at_level(logging.WARNING):
        assert deliver(50) == 1
    lost = [row for row in caplog.records if row.getMessage() == "browser_alert_not_recorded"]
    assert [(row.subscription_id, row.status) for row in lost] == [(1, 201)] and world.saved == []

    world.closed, world.on_push = False, lambda: None
    deliver(50)
    assert [pk for pk, _gate in world.pushes] == [1, 2]  # the first browser is not alerted again


def test_a_closed_space_gets_no_push(world):
    world.closed = True
    assert deliver(50) == 0
    assert world.pushes == []


def test_a_browser_ended_by_this_was_not_me_gets_no_push(world, monkeypatch):
    monkeypatch.setattr(browser_alerts, "is_dead", lambda row: row.pk == 1)
    assert browser_alerts.deliver_browser_alert(50) == 1
    assert [pk for pk, _gate in world.pushes] == [2]
