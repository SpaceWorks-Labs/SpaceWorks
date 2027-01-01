"""D04 round 40C shard 07 (machines and procurement): access expiry, quote expiry, supervised sessions, tag-outs,
the job sweep task, purchase stamps and purchase deletion.

The limit is the New York midnight ending the scenario day, or the stated span before it. ``owe_whole_charge``
compares money and ``perform_destroy`` asks only whether a time is recorded; their cases show the clock changes nothing.
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.round11_r40a_00_census_D04 import table
from tests.census.round11_r40c_01_census_D04 import probes
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def _k(path, name):
    return key(path, name)


def _no_transaction(patch):
    """These commands run inside ``transaction.atomic``; the rows here are stand-ins, so nothing is written."""
    from django.db import transaction
    patch.setattr(transaction.Atomic, "__enter__", lambda self: None)
    patch.setattr(transaction.Atomic, "__exit__", lambda self, *error: False)


class _Query:
    def __init__(self, rows=(), seen=None):
        self.rows, self.seen = list(rows), seen if seen is not None else []

    def filter(self, *a, **given):
        self.seen.append(given)
        return self

    def select_for_update(self, **given):
        return self

    def order_by(self, *names):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def exists(self):
        return bool(self.rows)

    def update(self, **given):
        return 0

    def __iter__(self):
        return iter(self.rows)


def grant_access(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    from apps.machines import access_grants_services as grants
    _no_transaction(patch)
    seen, made = [], []
    patch.setattr(grants, "require_module_locked", lambda space, module: space)
    patch.setattr(grants, "_validated", lambda *a: None)
    patch.setattr(grants, "MakerspaceMembership", NS(objects=_Query([NS()], seen)))

    class Grants(_Query):
        def create(self, **given):
            made.append(given)
            return NS(**given)

    patch.setattr(grants, "MachineAccessGrant", NS(objects=Grants([], seen)))
    patch.setattr(grants, "record", lambda *a, **k: None)
    patch.setattr(grants, "notify_access", lambda *a: None)
    space, member = case.space(), NS(pk=7)
    end = case.bounds[1]
    for at, live in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, at)
        made.clear()
        if live:
            assert invoke("actor", space, member, expires_at=end).expires_at == end
        else:
            with pytest.raises(ValidationError):
                invoke("actor", space, member, expires_at=end)
            assert not made, (case.name, at)
    assert all(given["makerspace"] is space for given in seen)


def owe_charge(invoke, case, patch):
    from apps.machines import job_refunds
    balance, added = Decimal("10.00"), []

    class Cases:
        def __init__(self, due, active=()):
            self.due, self.active = due, active

        def filter(self, **given):
            if "kind" in given:
                return _Query(["due"] if self.due else [])
            if "status__in" in given:
                return _Query([amount for amount in self.active if amount >= given["due_amount__gte"]])
            return self

    patch.setattr("apps.payments.services_refund_cases.open_due_case", lambda *a, **k: None)
    patch.setattr("apps.payments.refund_policy.refundable_balance", lambda payment, **_more: balance)
    patch.setattr("apps.payments.services_refund_partial.add_due_share",
                  lambda payment, **given: added.append(given["amount"]) or "added")
    patch.setattr(job_refunds, "_item", lambda payment: "item")
    cent = Decimal("0.01")
    for at in probes(case):
        freeze(patch, at)
        for cases, expected in ((Cases(False), None), (Cases(True, [balance - cent]), "added"),
                                (Cases(True, [balance]), None), (Cases(True, [balance + cent]), None)):
            patch.setattr(job_refunds, "RefundCase", NS(
                objects=cases, ReasonCode=NS(STAFF_CANCELLED="staff_cancelled"), Kind=NS(DUE="due"),
                ACTIVE_STATUSES=("open",)))
            added.clear()
            assert invoke("payment", "actor") == expected, (case.name, at)
            assert added == ([balance] if expected else [])


def quote_expiry(invoke, case, patch):
    from apps.machines.job_charges import SUBJECT
    from apps.payments.models import Payment
    from tests.census.round11_mk_01_census_D04 import machine_job
    closed = []
    patch.setattr("apps.payments.reconciliation_rail.close_rail_unlocked",
                  lambda payment, **given: closed.append(payment.pk) or "closed")
    patch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", lambda space: None)
    end = case.bounds[1]
    world = mk_world(case)
    row = machine_job(world.space, world.ctx, end - DAY)
    # Set-up only: ``status`` is workflow-managed on the scoped manager.
    type(row)._base_manager.filter(pk=row.pk).update(status="quoted", prepay=True,
                                                     quote_approved_at=end - DAY, quote_expires_at=end)
    row.refresh_from_db()
    payment = fill(Payment, world.ctx, makerspace=world.space, subject_type=SUBJECT, subject_id=row.pk,
                   status=Payment.Status.PENDING, amount=Decimal("5"), currency="inr")
    for at, expired in zip(probes(case), (False, True, True), strict=True):
        closed.clear()
        assert invoke(row, at) == ("closed" if expired else None), (case.name, at)
        assert closed == ([payment.pk] if expired else [])


def _session(case):
    saved = []
    session = NS(pk=3, makerspace=case.space(), makerspace_id=123, machine_id=4, machine=NS(machine_type_id=5),
                 opened_at=case.bounds[1] - DAY, closed_at=None, closed_by=None, uses=NS(count=lambda: 0),
                 save=lambda update_fields: saved.append(update_fields))
    return session, saved


def _supervision(patch, session, seen):
    from apps.machines import supervised_close as close
    from apps.machines import tagout_sessions
    _no_transaction(patch)
    table(patch, tagout_sessions.MachineDowntime)  # no tag-out: the session is billed to the end asked for
    patch.setattr(close, "supervised", NS(_locked=lambda row: row, supervised_on=lambda space: True))
    patch.setattr(close, "SupervisedUse", NS(objects=_Query([], seen)))
    patch.setattr(close, "SupervisedSession", NS(objects=_Query([session], seen)))
    patch.setattr(close, "record", lambda *a, **k: None)
    return close


def outage_close(invoke, case, patch):
    session, saved = _session(case)
    seen = []
    _supervision(patch, session, seen)
    for at in probes(case):
        freeze(patch, at)
        session.closed_at = None
        invoke(NS(makerspace_id=123, pk=4), actor="actor", cause="outage")
        assert (session.closed_at, session.closed_by) == (at, "actor"), (case.name, at)
    assert seen[0] == {"makerspace_id": 123, "machine_id": 4, "closed_at__isnull": True} and len(saved) == 3


def lost_instructor_close(invoke, case, patch):
    session, _ = _session(case)
    close = _supervision(patch, session, [])
    patch.setattr(close, "may_still_lead", lambda row: False)
    for at in probes(case):
        freeze(patch, at)
        session.closed_at = None
        assert invoke(session) is session
        assert session.closed_at == at, (case.name, at)


def settle(invoke, case, patch):
    session, _ = _session(case)
    close = _supervision(patch, session, [])
    patch.setattr(close, "may_still_lead", lambda row: True)
    end = case.bounds[1]
    patch.setattr("apps.makerspaces.opening_hours.closing_time", lambda space, opened: end)
    for at, shut in zip(probes(case), (False, True, True), strict=True):
        freeze(patch, at)
        session.closed_at = None
        assert invoke(session, now=at) is shut, (case.name, at)
        assert session.closed_at == (end if shut else None)  # the closing time, not the sweep's clock


def release_tagout(invoke, case, patch):
    from apps.machines import access, tagout
    from apps.machines.models import MachineDowntime
    from tests.census.round11_mk_01_census_D04 import machine_kit
    patch.setattr(access, "can_manage_machine", lambda actor, machine: True)
    patch.setattr(tagout, "_notify", lambda *a: None)
    end = case.bounds[1]
    edge = end - timedelta(seconds=5)
    for ended, carried in ((edge - EDGE, False), (edge, True), (edge + EDGE, True)):
        world = mk_world(case)
        _, machine = machine_kit(world.space, world.ctx)
        stamp(machine, status="maintenance")
        freeze(patch, end - DAY)  # ``started_at`` is set on insert and must not be after ``ended_at``
        before = MachineDowntime.objects.create(makerspace=world.space, machine=machine, kind="maintenance",
                                                started_by=world.actor, reason="motor", ended_at=end + DAY)
        stamp(before, started_at=end - DAY, ended_at=ended)
        tag = MachineDowntime.objects.create(makerspace=world.space, machine=machine, kind=tagout.KIND,
                                             started_by=world.actor)
        stamp(tag, started_at=end)
        freeze(patch, end + DAY)
        assert invoke(machine, world.actor, "checked").ended_at == end + DAY
        reopened = MachineDowntime.objects.get(machine=machine, ended_at__isnull=True)
        assert reopened.reason == ("motor" if carried else ""), (case.name, ended)


def sweep_task(invoke, case, patch):
    calls = []
    patch.setattr("apps.machines.job_sweeps.run_job_flow_sweep", lambda: calls.append("sweep") or {"rows": 1})
    patch.setattr("apps.machines.job_money_gate.reevaluate_held_heads", lambda: calls.append("heads"))
    for at in probes(case):  # the task reads no clock of its own: each call runs both steps
        freeze(patch, at)
        calls.clear()
        assert invoke() == {"rows": 1}
        assert calls == ["sweep", "heads"], (case.name, at)


def purchase_stamps(invoke, case, patch):
    from apps.procurement.models import ToBuyItem
    status = ToBuyItem.Status

    def item(state, **stamped):
        saved = []
        values = {"ordered_at": None, "received_at": None, "purchaser": None, "purchaser_id": None, **stamped}
        return NS(status=state, save=lambda update_fields: saved.append(update_fields), **values), saved

    for at in probes(case):
        freeze(patch, at)
        ordered, _ = item(status.ORDERED)
        invoke(ordered, "actor")
        assert (ordered.ordered_at, ordered.received_at) == (at, None), (case.name, at)
        received, _ = item(status.RECEIVED, ordered_at=at - DAY)
        invoke(received, "actor", status.ORDERED)
        assert (received.ordered_at, received.received_at) == (at - DAY, at)
        kept, saved = item(status.RECEIVED, received_at=at - DAY)
        invoke(kept, "actor", status.ORDERED)
        assert kept.received_at == at - DAY and not saved


def destroy_purchase(invoke, case, patch):
    from apps.procurement import views_items as views
    from apps.procurement.models import ToBuyItem
    _no_transaction(patch)
    done = []

    class Refused(Exception):
        pass

    def refuse(item, code, *a, **k):
        raise Refused(code)

    current = {}
    patch.setattr(views, "lock_makerspace_rows", lambda *a, **k: None)
    patch.setattr(views, "get_object_or_404", lambda *a, **k: current.get("item", True))
    patch.setattr(views, "_scoped_items", lambda actor: None)
    patch.setattr(views.access, "scope_items", lambda *a: _Query())
    patch.setattr(views, "require_item_switch", lambda item: None)
    patch.setattr(views, "purchase_recorded", lambda item, lock: False)
    patch.setattr(views, "ever_received", lambda item: False)
    patch.setattr(views, "_refuse_if_settled", refuse)
    patch.setattr(views, "audit", NS(record=lambda *a, **k: None))
    patch.setattr(views, "decline", lambda item: done.append("declined"))
    view = NS(request=NS(user="actor"), _assert_can_manage=lambda item: None)
    for at in probes(case):
        freeze(patch, at)
        for moved in (None, at - DAY, at, at + DAY):
            done.clear()
            current["item"] = NS(pk=1, makerspace_id=123, makerspace="space", status=ToBuyItem.Status.ORDERED,
                                 moved_to_inventory_at=moved, delete=lambda: done.append("deleted"))
            if moved is None:
                invoke(view, current["item"])
                assert done == ["declined", "deleted"], (case.name, at)
            else:  # any recorded move keeps the row, whether it reads as past or future
                with pytest.raises(Refused):
                    invoke(view, current["item"])
                assert done == []


def _case(path, name, exercise):
    return _k(path, name), callable_case(_k(path, name), exercise)


CASES = dict([
    _case("machines.access_grants_services", "grant_access", grant_access),
    _case("machines.job_refunds", "owe_whole_charge", owe_charge),
    _case("machines.supervised_close", "close_for_outage", outage_close),
    _case("machines.supervised_close", "close_if_instructor_lost", lost_instructor_close),
    _case("machines.supervised_close", "settle", settle),
    _case("procurement.services_bought", "stamp_progress", purchase_stamps),
    _case("procurement.views_items", "ToBuyDetailView.perform_destroy", destroy_purchase),
])
_DATABASE = dict([
    _case("machines.quote_rail", "close_expired_quote_rail", quote_expiry),
    _case("machines.tagout", "release", release_tagout),
    _case("machines.tasks_jobs", "sweep_job_flow_task", sweep_task),
])
CASES.update(_DATABASE)
DATABASE_CASES = set(_DATABASE)
