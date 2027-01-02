"""The exact age and backoff cutoffs that admit financial recovery work."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_mk_world_census_D04 import freeze_module, mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def missing_loan_charge(invoke, case, patch):
    from apps.hardware_requests import loan_charges_issue
    from apps.hardware_requests.models import HardwareRequest
    from tests.return_helpers import make_issued_request, make_product

    world, end = seed_world(case.now), case.bounds[1]
    freeze(patch, end - timedelta(days=7))
    row = make_issued_request(world.space, world.actor, [(make_product(world.space), 1)])
    HardwareRequest.objects.filter(pk=row.pk).update(issued_at=end - timedelta(days=7))
    recover = Mock()
    patch.setattr(loan_charges_issue, "on_request_issued", recover)
    for at, due in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        recover.reset_mock()
        assert invoke(now=at, makerspace_id=world.space.pk) == {"processed": int(due), "skipped": 0}
        if due:
            recover.assert_called_once_with(row.pk, None)
        else:
            recover.assert_not_called()


def machine_charges(invoke, case, patch):
    from apps.audit import services as audit
    from apps.machines.models import Machine, MachineSession, MachineType

    world, end = seed_world(case.now), case.bounds[1]
    kind = MachineType.objects.create(makerspace=world.space, name="Training", slug="d04-training")
    machine = Machine.objects.create(makerspace=world.space, machine_type=kind, name="Training cutter")
    row = MachineSession.objects.create(makerspace=world.space, machine=machine, machine_type=kind, member=world.actor,
                                        source="staff", billable=True, started_at=end - timedelta(hours=1),
                                        ended_at=end - timedelta(minutes=16))
    freeze_module(patch, audit, end - timedelta(minutes=15))
    audit.record(None, "machine_session.charge_failed", makerspace=world.space, target=row)
    for at, expected in ((end - EDGE, []), (end, [row.pk]), (end + EDGE, [row.pk])):
        assert list(invoke(at).values_list("pk", flat=True)) == expected
    audit.record(None, "machine_session.charge_checked_free", makerspace=world.space, target=row)
    assert not invoke(end + EDGE).exists()


def donations(invoke, case, patch):
    from apps.audit import services as audit
    from apps.payments.donations import settlement
    from apps.payments.donations.services import create_gift
    from apps.payments.models import Payment
    from tests.payments.test_audit_0120_seams_events_shop_membership_donations import _donor, _gift_space

    end = case.bounds[1]
    space = _gift_space(f"d04-gift-{case.name}")
    gift, payment = create_gift(space, _donor(space, f"d04-gift-{case.name}"), amount=Decimal("50"))
    Payment.objects.filter(pk=payment.pk).update(status="paid_online")
    freeze_module(patch, audit, end - timedelta(minutes=15))
    audit.record(None, "donation.settlement_failed", makerspace=space, target=payment)
    resume = Mock(wraps=settlement.resume_settlement)
    patch.setattr(settlement, "resume_settlement", resume)
    for at, calls, status in ((end - EDGE, 0, "pending"), (end, 1, "paid"), (end + EDGE, 1, "paid")):
        freeze(patch, at)
        assert invoke(space) is None
        gift.refresh_from_db()
        assert (resume.call_count, gift.status) == (calls, status)


def term_refund(case):
    from apps.payments.models import Payment, RefundCase

    world = mk_world(case)
    payment = Payment.objects.create(makerspace=world.space, member=world.term.membership.user, created_by=world.actor,
                                     subject_type="membership_term_start", subject_id=world.term.pk, amount=Decimal("10"),
                                     currency="usd", status="paid_offline")
    refund = RefundCase.objects.create(payment=payment, kind="request", area="membership", due_amount=Decimal("10"),
                                        reason_code="membership_cancelled")
    return world, payment, refund


def term_end(invoke, case, patch):
    from apps.audit import services as audit
    from apps.payments import refund_membership_term

    world, _, refund = term_refund(case)
    end = case.bounds[1]
    freeze_module(patch, audit, end - timedelta(minutes=15))
    for state in ("queued", "deferred"):
        audit.record(world.actor, f"payment.refund_case_term_end_{state}", makerspace=world.space,
                     target=refund, meta={"term_id": world.term.pk})
    finish = Mock()
    patch.setattr(refund_membership_term, "finish_term_end", finish)
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        freeze(patch, at)
        finish.reset_mock()
        invoke(world.space, limit=10)
        if due:
            finish.assert_called_once_with(refund, world.term.pk, world.actor)
        else:
            finish.assert_not_called()


def queue_term(invoke, case, patch):
    from apps.audit import services as audit
    from apps.audit.models import AuditLog

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        world, payment, refund = term_refund(case)
        freeze_module(patch, audit, at)
        assert invoke(refund, payment, world.actor) == world.term.pk
        entry = AuditLog.objects.get(makerspace=world.space, action="payment.refund_case_term_end_queued",
                                     target_id=str(refund.pk))
        assert (entry.created_at, entry.meta) == (at, {"term_id": world.term.pk})


def finish_term(invoke, case, patch):
    from apps.audit import services as audit
    from apps.audit.models import AuditLog

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        world, payment, refund = term_refund(case)
        freeze(patch, at)
        freeze_module(patch, audit, at)
        assert invoke(refund, world.term.pk, world.actor) is True
        freeze(patch, at + EDGE)
        assert invoke(refund, world.term.pk, world.actor) is False
        world.term.refresh_from_db()
        payment.refresh_from_db()
        assert (world.term.status, payment.status) == ("cancelled", "paid_offline")
        entry = AuditLog.objects.get(makerspace=world.space, action="payment.refund_case_term_end_completed",
                                     target_id=str(refund.pk))
        assert (entry.created_at, entry.meta) == (at, {"term_id": world.term.pk})


def term_log(invoke, case, patch):
    from apps.audit import services as audit

    world, _, refund = term_refund(case)
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze_module(patch, audit, at)
        first = audit.record(world.actor, "payment.refund_case_term_end_queued", makerspace=world.space, target=refund)
        assert invoke(world.space.pk, str(refund.pk)).filter(pk=first.pk).exists()
        assert not invoke(world.space.pk + 1, str(refund.pk)).exists()


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("hardware_requests.tasks_loans", "sweep_missing_loan_charges", missing_loan_charge),
        ("machines.sessions_sweep", "_failed_charges", machine_charges),
        ("payments.donations.tasks", "sweep_paid_donations", donations),
        ("payments.refund_membership_term", "retry_term_ends", term_end),
        ("payments.refund_membership_term", "queue_term_end", queue_term),
        ("payments.refund_membership_term", "finish_term_end", finish_term),
        ("payments.refund_membership_term", "_term_end_log", term_log),
    )
}
DATABASE_CASES = set(CASES)
