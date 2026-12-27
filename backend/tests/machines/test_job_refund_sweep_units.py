"""T5: a stopped prepaid job whose refund case could not be opened is found again. No database."""
from unittest.mock import create_autospec
from datetime import datetime, timezone
from types import SimpleNamespace as NS

import pytest
from django.db import transaction

from apps.machines import job_charges, job_refund_sweep, job_refunds
from apps.payments import services_refund_cases

SPACE = NS(pk=1)
SINCE = datetime(2026, 12, 26, tzinfo=timezone.utc)


class _Rows(list):
    def _same(self, *_a, **_k):
        return self

    order_by = values_list = select_related = exclude = _same

    def exists(self):
        return bool(self)


@pytest.fixture
def world(monkeypatch):
    """One stopped job with one charge; `seen` holds every attempt at its refund."""
    state = NS(meta={"request_id": 5, "previous_status": "accepted", "cancelled_by": "staff"}, assessed=False, seen=[], later=[],
               payment=NS(pk=8, status="paid_offline", subject_type="machine_service_request", subject_id=5))
    patch = monkeypatch.setattr
    patch(transaction.Atomic, "__enter__", lambda _self: None)
    patch(transaction.Atomic, "__exit__", lambda *_: None)
    patch(job_refund_sweep.AuditLog, "objects", NS(filter=lambda **_: _Rows([state.meta])))
    patch(job_refund_sweep.MachineServiceRequest, "objects", NS(
        filter=lambda *_a, **found: _Rows(
            state.later if "pk__gt" in found else [NS(pk=5, makerspace_id=1, reprint_of_id=None)])))
    patch(job_refund_sweep, "lock_makerspaces", create_autospec(job_refund_sweep.lock_makerspaces, return_value=None))
    patch(job_refund_sweep, "_assessed", lambda _payment: state.assessed)
    patch(job_charges, "prepaid_payment", lambda _job: state.payment)
    patch(services_refund_cases, "_lock_payment", create_autospec(services_refund_cases._lock_payment, side_effect=lambda *_a, **_k: state.payment))
    patch(job_refunds, "refund_stopped_job", lambda job, actor, *, by_owner: state.seen.append((job.pk, by_owner)) or "case")
    return state


def _steps():
    return list(job_refund_sweep.job_steps(SPACE, since=SINCE))


@pytest.mark.parametrize(("who", "by_owner"), [("staff", False), ("owner", True), (None, False)])
def test_a_missed_case_is_opened_as_the_cancellation_would_have(world, who, by_owner):
    world.meta["cancelled_by"] = who
    [(subject, work)] = _steps()
    assert (subject, work()) == (("machine_service_request", 5), "case")
    assert world.seen == [(5, by_owner)]


def test_a_charge_that_has_its_case_is_left_alone(world):
    [(_subject, work)] = _steps()
    world.assessed = True  # a person was faster
    assert work() is None and world.seen == []
    assert _steps() == []


def test_a_charge_that_pays_for_a_later_re_run_opens_no_case(world):
    [(_subject, work)] = _steps()
    world.later = [NS(pk=6)]  # made while the sweep ran
    assert work() is None and world.seen == []
    assert _steps() == []


def test_only_a_re_run_that_the_same_charge_pays_for_counts(monkeypatch):
    asked = {}
    monkeypatch.setattr(job_refund_sweep.MachineServiceRequest, "objects", NS(
        filter=lambda *_a, **found: asked.update(found) or _Rows()))
    assert job_refund_sweep._paid_for_a_later_job(NS(pk=5, makerspace_id=1, reprint_of_id=3)) is False
    assert (asked["prepay"], asked["pk__gt"], asked["makerspace_id"]) == (True, 5, 1)


@pytest.mark.parametrize(("status", "previous", "found"), [
    ("pending", "accepted", 1), ("pending", "in_progress", 0), ("paid_online", "in_progress", 1),
    ("waived", "accepted", 0), ("canceled", "accepted", 0)])
def test_only_an_open_or_paid_charge_is_looked_at(world, status, previous, found):
    world.payment.status, world.meta["previous_status"] = status, previous
    assert len(_steps()) == found


def test_the_refund_sweep_repeats_the_step(world):
    from apps.payments import refund_case_sweeper

    counts = {"opened": 0, "skipped": 0, "failed": 0}
    refund_case_sweeper._repeat_steps(SPACE, (job_refund_sweep.job_steps,), since=SINCE, limit=5, counts=counts)
    assert (world.seen, counts["opened"]) == ([(5, False)], 1)


def test_an_error_never_undoes_the_cancellation(monkeypatch, world, caplog):
    monkeypatch.setattr(job_refunds, "refund_stopped_job", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert job_refunds.on_cancel_before_start(NS(pk=5), None, by_owner=True) is None
    assert caplog.records[-1].message == "machine_job_cancel_refund_not_opened"
