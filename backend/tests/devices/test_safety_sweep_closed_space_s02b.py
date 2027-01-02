"""Idle machines are switched off in a closed space too, and nobody's session is touched there (decision 2352)."""
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import pytest
from django.utils import timezone

from apps.devices import services_adapter_safety as safety
from apps.devices.models import AdapterBinding
from apps.makerspaces import servability
from apps.space_controls import write_policy
from apps.tenant_migration import gate_runtime
from tests.devices.test_safety_power_off_s02b import Lab

Gate = gate_runtime.SourceMigrationGate
NOW = timezone.now()
SPACES = {
    "open": (("active", None, ""), None), "paused": (("suspended", None, ""), None), "read-only": (("active", NOW, "manual"), None),
    "backup": (("active", None, ""), Gate.Purpose.BACKUP), "move": (("active", None, ""), Gate.Purpose.MIGRATION),
}


@contextmanager
def _boundary(space_id):
    gate_runtime._assert_gate_state(space_id)
    yield


@pytest.fixture
def sweep(monkeypatch):
    """The real sweep, fan-out, write guard and gate check; only the rows are answered here."""
    lab = Lab(monkeypatch, auto_off_idle_minutes=3, max_session_minutes=30)
    lab.report()

    def run(space):
        row, purpose = SPACES[space]
        lab.bridge.space.lifecycle_state = row[0]
        gate = purpose and Gate(makerspace_id=1, state=Gate.State.QUIESCED, purpose=purpose, presign_drain_until=NOW)
        rows = SimpleNamespace(only=lambda *names: SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: gate)))
        monkeypatch.setattr(Gate, "objects", rows)
        monkeypatch.setattr(gate_runtime, "boundary_tenant_write", _boundary)
        monkeypatch.setattr(gate_runtime, "assert_write_allowed", gate_runtime._assert_gate_state)
        monkeypatch.setattr("apps.tenant_rls.context.tenant_context", lambda *args, **kwargs: nullcontext())
        monkeypatch.setattr("apps.devices.adapter_access.adapters_enabled", lambda space_id, *_rest: True)
        monkeypatch.setattr(safety, "lock_tenant", lambda pk: seen.append(servability.servable_states()))
        monkeypatch.setattr(AdapterBinding, "objects", _Bindings(lab.binding))
        seen = []
        with mock.patch("apps.makerspaces.models.Makerspace.objects") as spaces:
            spaces.filter.return_value.values_list.return_value.first.return_value = row
            counts = safety.sweep_safety(now=lab.bridge.now)
        assert not write_policy.machine_stop_permitted()
        assert all(servability.SUSPENDED in states for states in seen)  # the tenant lock admits a paused space
        return counts

    return lab, run


class _Bindings:
    def __init__(self, binding):
        self.binding = binding

    select_related = filter = distinct = lambda self, *args, **kwargs: self  # noqa: E731
    order_by = lambda self, *names: [1]  # noqa: E731
    values_list = filter

    def __iter__(self):
        return iter([self.binding])


@pytest.mark.parametrize(("space", "off"), [("open", 1), ("paused", 1), ("read-only", 1), ("backup", 1), ("move", 0)])
def test_an_idle_machine_is_switched_off_in_every_state_but_a_move(sweep, space, off):
    lab, run = sweep
    lab.later(4)
    counts = run(space)
    assert (counts["auto_off"], counts["skipped"], len(lab.bridge.commands)) == (off, 1 - off, off)


@pytest.mark.parametrize("space", ["paused", "backup"])
def test_a_session_that_runs_is_neither_ended_nor_cut_off_in_a_closed_space(sweep, space):
    lab, run = sweep
    lab.session()
    lab.later(4 if space == "backup" else 25)
    counts = run(space)
    assert (counts["session_ended"], counts["auto_off"], len(lab.sessions), lab.bridge.commands) == (0, 0, 1, [])


@pytest.mark.parametrize(("minutes", "off"), [(29, 0), (31, 1)])
def test_a_forgotten_session_does_not_keep_a_machine_on_in_a_paused_space(sweep, minutes, off):
    """screens-02b-r6 F4: the longest session is 30 minutes, and nobody is there to end it."""
    lab, run = sweep
    session = lab.session()
    lab.later(minutes)
    counts = run("paused")
    assert (counts["session_ended"], counts["auto_off"], session.ended_at) == (0, off, None)


@pytest.mark.parametrize("space", ["open", "read-only"])
def test_the_session_limit_works_as_before_where_it_did(sweep, space):
    lab, run = sweep
    lab.session()
    lab.later(60)
    assert run(space)["session_ended"] == 1


@pytest.mark.parametrize(("space", "off"), [("backup", 0), ("paused", 1)])
def test_an_old_idle_report_counts_only_where_nobody_can_start(sweep, space, off):
    lab, run = sweep
    lab.later(20)
    assert run(space)["auto_off"] == off


def test_a_paused_space_switches_an_idle_machine_off_once(sweep):
    lab, run = sweep
    lab.later(20)
    assert run("paused")["auto_off"] == 1
    lab.bridge.ack(lab.bridge.lease())
    lab.later(timedelta(days=2).total_seconds() / 60)
    assert run("paused")["auto_off"] == 0
