"""T5: the refund case of a stopped prepaid job that could not be opened comes from the refund sweep, once."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db.models import QuerySet
from django.utils import timezone

from apps.machines import job_refunds
from apps.machines.models import MachineServiceRequest
from apps.machines.service_workflow_cancel import cancel
from apps.payments import refund_case_sweeper
from apps.payments.models import Payment, RefundCase
from apps.payments.services_refund_decisions import decline_case
from tests.machines.eta_helpers import job, world
from tests.machines.session_helpers import features

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("by_owner", [True, False])
def test_the_sweep_opens_the_missed_case_once(monkeypatch, by_owner):
    monkeypatch.setattr(refund_case_sweeper, "deploy_watermark", lambda: timezone.now() - timedelta(days=30))
    w = world(f"job-sweep-{by_owner}".lower())
    features(w.space, ("machines.job_requests", "charges.enabled", "charges.machines"))
    row = job(w)
    MachineServiceRequest.objects.filter(pk=row.pk).update(prepay=True)
    payment = Payment.objects.create(
        makerspace=w.space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST, subject_id=row.pk,
        status=Payment.Status.PAID_OFFLINE, amount="12.00", currency="usd", created_by=w.staff, member=row.member)
    real = job_refunds.refund_stopped_job
    monkeypatch.setattr(job_refunds, "refund_stopped_job", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("boom")))
    row.refresh_from_db()
    cancel(row, row.member if by_owner else w.staff, reason="Stopped", by_owner=by_owner)
    assert not RefundCase.objects.filter(payment=payment).exists()
    monkeypatch.setattr(job_refunds, "refund_stopped_job", real)

    refund_case_sweeper.rebuild_missed_refund_cases(makerspace_id=w.space.pk)
    refund_case_sweeper.rebuild_missed_refund_cases(makerspace_id=w.space.pk)

    case = RefundCase.objects.get(payment=payment)
    assert (case.due_amount, case.reason_code) == (Decimal("12"), "job_cancelled" if by_owner else "staff_cancelled")
    decline_case(case, actor=w.staff, note="Kept")  # staff answered: it is not asked again
    refund_case_sweeper.rebuild_missed_refund_cases(makerspace_id=w.space.pk)
    assert RefundCase.objects.filter(payment=payment).count() == 1


@pytest.mark.parametrize(("later", "prepay", "cases"), [
    ("completed", True, 0), ("in_progress", True, 0), ("cancelled", True, 1), (None, True, 1), ("completed", False, 1)])
def test_a_stopped_re_run_opens_no_case_when_a_later_one_uses_the_money(monkeypatch, later, prepay, cases):
    monkeypatch.setattr(refund_case_sweeper, "deploy_watermark", lambda: timezone.now() - timedelta(days=30))
    w = world(f"job-rerun-{later}-{prepay}".lower().replace("_", "-"))
    features(w.space, ("machines.job_requests", "charges.enabled", "charges.machines"))
    rows = MachineServiceRequest.objects
    root = job(w)
    stopped = job(w, "Second try", member=root.member)
    QuerySet.update(rows.filter(pk=root.pk), prepay=True, status="failed")  # past the workflow guard
    rows.filter(pk=stopped.pk).update(prepay=True, reprint_of=root)
    payment = Payment.objects.create(
        makerspace=w.space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST, subject_id=root.pk,
        status=Payment.Status.PAID_OFFLINE, amount="12.00", currency="usd", created_by=w.staff, member=root.member)
    real = job_refunds.refund_stopped_job
    monkeypatch.setattr(job_refunds, "refund_stopped_job", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("boom")))
    stopped.refresh_from_db()
    cancel(stopped, w.staff, reason="Stopped", by_owner=False)
    monkeypatch.setattr(job_refunds, "refund_stopped_job", real)
    if later:
        third = job(w, "Third try", member=root.member)
        QuerySet.update(rows.filter(pk=third.pk), prepay=prepay, reprint_of=root, status=later)

    refund_case_sweeper.rebuild_missed_refund_cases(makerspace_id=w.space.pk)

    assert RefundCase.objects.filter(payment=payment).count() == cases
