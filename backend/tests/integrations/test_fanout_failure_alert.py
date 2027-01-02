"""A notice that could not be handed out to its readers tells the operators, and a finished one closes the alert."""
from types import SimpleNamespace

import pytest

from apps.integrations import operation_failure_hooks as hooks

pytestmark = pytest.mark.area_notifications


def test_a_dead_notice_job_alerts_once_and_a_waiting_one_does_not(monkeypatch):
    told = []
    monkeypatch.setattr(hooks, "safely", lambda **alert: told.append(alert))
    space = object()

    def job(state):
        return SimpleNamespace(makerspace=space, context={"fanout": {"state": state}})

    for waiting in (job("queued"), job("running"), SimpleNamespace(makerspace=space, context={})):
        hooks.fanout(waiting)
    assert told == []
    dead, done = job("dead"), job("done")
    hooks.fanout(dead)
    hooks.fanout(done)
    assert [(alert["event"], alert["recovered"], alert["source"]) for alert in told] == [
        ("fanout_dead", False, dead), ("fanout_dead", True, done)]
    assert all(alert["space"] is space for alert in told)
