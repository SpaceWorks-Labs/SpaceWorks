"""backend-B18 round 2: the races and edges the money table does not reach."""
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from apps.audit.models import AuditLog
from apps.machines import consumable_usage, supervised, tagout
from apps.machines.models import MachineServiceRequest
from apps.machines.service_workflow import cancel, complete, create_reprint, reject
from apps.payments.models import Payment, RefundCase
from apps.payments.refund_policy import refundable_balance
from tests.machines.b18_money import build

pytestmark = pytest.mark.django_db


def test_a_checkout_that_settles_while_cancelling_still_opens_the_refund_case(monkeypatch):
    from apps.machines import job_charges
    from apps.payments import reconciliation
    w, row, payment = build("b18r2-race", "unpaid", "approved")
    # The settlement commits before the cancellation gets its lock; the cancellation still holds the
    # pending row it read earlier.
    stale = Payment.objects.get(pk=payment.pk)
    reconciliation.mark_offline(payment, w.staff, settlement=_settlement())
    monkeypatch.setattr(job_charges, "prepaid_payment", lambda job: stale)
    reject(row, w.staff, reason="No")
    assert RefundCase.objects.get(payment=payment).reason_code == RefundCase.ReasonCode.STAFF_CANCELLED


def _settlement():
    from tests.return_helpers import settlement_details
    return settlement_details()


def test_a_price_drop_case_does_not_stop_the_whole_charge_being_owed():
    from apps.payments.services_refund_partial import add_due_share
    w, row, payment = build("b18r2-drop", "paid", "accepted")
    payment.refresh_from_db()
    with transaction.atomic():
        add_due_share(payment, amount=Decimal("1.00"), reason_code=RefundCase.ReasonCode.PRICE_DROP,
                      actor=w.staff, snapshot={"source": "test"})
    cancel(row, w.staff)
    payment.refresh_from_db()
    owed = RefundCase.objects.filter(payment=payment, status__in=RefundCase.ACTIVE_STATUSES)
    assert [case.due_amount for case in owed] == [refundable_balance(payment)]


def test_a_late_member_fault_is_recorded_with_the_reprint():
    w, row, _ = build("b18r2-fault", "paid", "failed_unknown")
    rerun = create_reprint(row, w.staff, fault="member")
    row.refresh_from_db()
    assert (row.fail_fault, rerun.prepay, rerun.quote_snapshot) == ("member", False, None)
    assert AuditLog.objects.filter(action="machine_service.fault_recorded", target_id=str(row.pk)).exists()


def test_a_reprint_after_the_space_failed_keeps_the_approved_quote():
    w, row, _ = build("b18r2-quote", "none", "failed_space")
    rerun = create_reprint(row, w.staff)
    assert rerun.quote_snapshot == row.quote_snapshot and rerun.quote_approved_at == row.quote_approved_at


def test_a_reprint_of_a_delivered_prepaid_job_is_charged():
    w, row, _ = build("b18r2-done", "paid", "running")
    done = complete(row, w.staff, actual_minutes=20, consumptions=[])
    assert create_reprint(done, w.staff).prepay is False


def _session(slug):
    from apps.machines.models import CertificationGrant
    from tests.machines.test_induction_supervised_l3a import _member, _world
    w = _world(slug)
    instructor, membership = _member(w.space, f"{slug}-instructor")
    CertificationGrant.objects.create(certification_type=w.cert, membership=membership, granted_by=w.manager)
    session = supervised.open_session(w.machine, instructor)
    student, _ = _member(w.space, f"{slug}-student")
    supervised.add_supervisee(session, student, actor=instructor)
    return w, instructor, session, supervised.start_use(session, student, actor=instructor)


def test_ending_a_use_locks_the_session_before_the_use():
    _, instructor, _, use = _session("b18r2-order")
    with CaptureQueriesContext(connection) as queries:
        supervised.end_use(use, actor=instructor)
    locks = [q["sql"] for q in queries if "FOR UPDATE" in q["sql"] or "FOR NO KEY UPDATE" in q["sql"]]
    at = {name: next(i for i, sql in enumerate(locks) if f'FROM "machines_{name}"' in sql)
          for name in ("supervisedsession", "superviseduse")}
    assert at["supervisedsession"] < at["superviseduse"]


def test_tagging_a_machine_out_ends_its_supervised_uses():
    w, _, session, use = _session("b18r2-tag")
    w.space.enabled_features = sorted({*w.space.enabled_features, "safety.tagout"})
    w.space.save(update_fields=["enabled_features"])
    tagout.tag_out(w.machine, w.manager, "Guard is loose")
    session.refresh_from_db()
    use.refresh_from_db()
    assert session.closed_at is not None and use.ended_at is not None


def test_material_recorded_before_the_run_is_costed_once():
    from apps.machines import consumable_costs, consumable_stock
    from apps.machines.models_tracking import ConsumableCostRecord
    from tests.machines.test_b18_member_claims import _world
    w, row = _world("accepted")
    w.pool.unit_cost, w.pool.cost_currency, w.pool.cost_unit = Decimal("2"), "INR", w.pool.unit
    w.pool.save(update_fields=["unit_cost", "cost_currency", "cost_unit"])
    consumable_usage.record_actuals(row, w.actor, [{"key": "ply", "quantity": "10"}], source="staff")
    consumable_stock.return_before_run(row, w.actor, w.pool)
    row.run_consumable_pool, row.actual_consumed_quantity = w.pool, Decimal("25")
    consumable_costs.record_service_cost(row, w.actor)
    total = sum(r.quantity for r in ConsumableCostRecord.objects.filter(makerspace=w.space))
    assert total == Decimal("25")


def test_a_member_reads_the_job_intake_while_the_public_site_is_off():
    from rest_framework.test import APIClient
    w, row, _ = build("b18r2-intake", "none", "accepted")
    from apps.makerspaces.models import MakerspaceMembership
    from apps.accounts.models import User
    from tests.return_helpers import make_member
    member = make_member("b18r2-intake-reader", w.space, membership_role="member", role=User.Role.REQUESTER)
    MakerspaceMembership.objects.filter(user=member, makerspace=w.space).update(status="active")
    w.space.public_site_enabled = False
    w.space.save(update_fields=["public_site_enabled"])
    url = f"/api/v1/public/{w.space.slug}/machine-types/{w.kind.pk}/intake"
    client = APIClient()
    assert client.get(url).status_code == 400
    client.force_authenticate(member)
    assert client.get(url).status_code == 200
