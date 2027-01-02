"""money-once: a maintenance log with a cost, and a schedule run, are booked once per Idempotency-Key (no database)."""

from unittest.mock import create_autospec
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.machines.models import Machine
from apps.maintenance import services_workflows
from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule, SubjectMaintenanceLog, SubjectMaintenanceSchedule
from apps.maintenance.repairs import maintenance_subjects
from tests.once_helpers import ACTOR, Log, Rows, books_once


@pytest.fixture
def world(monkeypatch):
    machine = Machine(pk=5, makerspace_id=1)
    machine._state.fields_cache["makerspace"] = SimpleNamespace(pk=1)
    rows = Rows(MaintenanceLog)
    log, spent = Log(monkeypatch), []
    monkeypatch.setattr(services_workflows, "lock_machine", create_autospec(services_workflows.lock_machine, side_effect=lambda *args: machine))
    monkeypatch.setattr(services_workflows, "prepare_machine", lambda *args, **kwargs: None)
    monkeypatch.setattr(services_workflows, "notify_maintenance_lifecycle", lambda *args, **kwargs: None)
    monkeypatch.setattr(services_workflows, "MaintenanceLog", SimpleNamespace(objects=rows))
    monkeypatch.setattr("apps.maintenance.ledger.post_machine_log", lambda *args, **kwargs: spent.append(1))
    monkeypatch.setattr(services_workflows, "record", log.record)
    return SimpleNamespace(machine=machine, rows=rows, log=log, spent=spent)


def test_a_repeated_log_books_its_cost_once(world):
    def send(key, actor, cost="30"):
        return services_workflows.log_maintenance.__wrapped__(
            world.machine, actor=actor, summary="New belt", cost=Decimal(cost), idempotency_key=key)
    books_once(send, lambda: len(world.spent), lambda key: send(key, ACTOR, "31"))


def test_a_repeated_completion_moves_the_due_date_once(world, monkeypatch):
    schedule = MaintenanceSchedule(pk=8, machine=world.machine, interval_days=30, next_due=date(2026, 12, 21), is_active=True)
    moved = []
    monkeypatch.setattr(schedule, "save", lambda **_kwargs: moved.append(1))
    monkeypatch.setattr(services_workflows.rbac, "scope_by_makerspace",
                        lambda *args, **kwargs: SimpleNamespace(get=lambda **_wanted: schedule))
    monkeypatch.setattr(services_workflows, "next_due_after_completion", lambda _row, _at: date(2027, 1, 20))
    monkeypatch.setattr("apps.maintenance.meters.completed_meter", lambda *args: None)

    def send(key, actor, cost="30"):
        return services_workflows.complete_due.__wrapped__(
            schedule, actor=actor, summary="Service",
            performed_at=datetime(2026, 12, 21, 9, tzinfo=timezone.utc), cost=Decimal(cost), idempotency_key=key)
    world.rows.defaults["performed_at"] = None
    books_once(send, lambda: len(moved), lambda key: send(key, ACTOR, "31"))
    assert len(world.spent) == 3


def test_a_repeated_item_or_room_run_is_booked_once(monkeypatch):
    schedule = SubjectMaintenanceSchedule(pk=6, makerspace_id=1, subject_type="bookable_space", interval_days=30,
                                          next_due=date(2026, 12, 21), is_active=True)
    schedule._state.fields_cache["makerspace"] = SimpleNamespace(pk=1)
    rows, spent = Rows(SubjectMaintenanceLog), []
    monkeypatch.setattr(schedule, "save", lambda **_kwargs: None)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", lambda _space: None)
    monkeypatch.setattr(maintenance_subjects, "lock_related_makerspaces", create_autospec(maintenance_subjects.lock_related_makerspaces, side_effect=lambda *args, **kwargs: SimpleNamespace(
        select_for_update=lambda **_of: SimpleNamespace(get=lambda: schedule))))
    monkeypatch.setattr(maintenance_subjects, "_require_switch", lambda *args: None)
    monkeypatch.setattr(maintenance_subjects, "_subject", lambda _schedule: None)
    monkeypatch.setattr(maintenance_subjects, "_name", lambda _subject: "Room")
    monkeypatch.setattr(maintenance_subjects, "_may_run", lambda *args: True)
    monkeypatch.setattr(maintenance_subjects, "to_local", lambda _space, at: at)
    monkeypatch.setattr("apps.maintenance.models.SubjectMaintenanceLog", SimpleNamespace(objects=rows))
    monkeypatch.setattr("apps.maintenance.ledger.post_subject_log", lambda *args, **kwargs: spent.append(1))
    monkeypatch.setattr(maintenance_subjects, "audit", Log(monkeypatch))

    def send(key, actor, cost="30"):
        return maintenance_subjects.run.__wrapped__(actor, schedule, summary="Lamps", cost=Decimal(cost), idempotency_key=key)
    books_once(send, lambda: len(spent), lambda key: send(key, ACTOR, "31"))
