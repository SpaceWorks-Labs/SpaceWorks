"""Loan charges at issue: the deposit gate, the deposit, and rental charged at checkout.

Split out of `loan_payments.py` (still the public barrel). Every entry point swallows
payment failures, because a provider outage must never stop a handover. Amounts come
from the pricing kernel (`apps.payments.pricing.quote`, lane L15), so the preview a
member saw and the charge raised are the same computation.

* Deposit: release-1 behaviour (fixed per loan, or per item) through the rate card;
  never discounted or waived. A deposit only ever BLOCKS a reviewed handover, and only
  when the space opted in; a direct or kiosk handout is never blocked (A10).
* Rental at checkout (A1): for the planned days to the due date, once per loan. Renewals
  are not charged in v1; an early return refunds nothing automatically.
"""

from contextlib import contextmanager

from django.db import transaction

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.hardware_requests import notifications
from apps.hardware_requests.loan_charges_common import (
    _existing,
    _get_or_create,
    _schedule_checkout,
    fee_exempt,
    loans_enabled,
    logger,
)
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.workflow_errors import DepositRequired
from apps.payments.models import MakerspacePaymentSettings, Payment
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


def deposit_quote(request):
    from apps.payments.pricing import quote

    return quote(request.makerspace, "loans", request, params={"components": ("deposit",)}, discounts=False)


def deposit_amount(request, settings_row=None):
    """Kept for callers of the barrel: the deposit this loan owes now."""
    return deposit_quote(request).total


def _blocking_quote(request):
    """The deposit that must be paid before this request is issued, or None when none blocks it."""
    settings_row = MakerspacePaymentSettings.for_makerspace(request.makerspace)
    if (not settings_row.loan_deposit_blocks_issue or not loans_enabled(request.makerspace)
            or fee_exempt(request)):
        return None
    priced = deposit_quote(request)
    return priced if priced.total > 0 else None


def deposit_unpaid(request):
    """Whether the deposit is still to be paid. Reads only: a deposit that was never raised counts as unpaid."""
    payment = _existing(request, Payment.SubjectType.LOAN_DEPOSIT)
    return payment is None or payment.status == Payment.Status.PENDING


def blocking_deposit_unpaid(request):
    """What `require_deposit_settled` would refuse, asked without raising the charge."""
    try:
        with transaction.atomic():
            return _blocking_quote(request) is not None and deposit_unpaid(request)
    except Exception:
        logger.exception("loan_deposit_gate_failed", extra={"request_id": request.pk})
        return False


def require_deposit_settled(request, actor):
    """Refuse an issue only while a blocking deposit is unpaid. Failing open on any
    payment-system error is deliberate: a Stripe outage is not a reason to keep tools
    on the shelf, and the deposit is still raised post-commit by `raise_deposit`."""
    try:
        if request.status != HardwareRequest.Status.ACCEPTED:
            return None
        priced = _blocking_quote(request)
        if priced is None:
            return None
        payment = _deposit(request, actor, priced)
    except Exception:
        logger.exception("loan_deposit_gate_failed", extra={"request_id": request.pk})
        return None
    if payment is not None and payment.status == Payment.Status.PENDING:
        raise DepositRequired(payment)
    return payment


def on_request_issued(request_id, actor):
    """Post-commit, for EVERY issue path (reviewed, direct, kiosk, self-checkout)."""
    deposit = raise_deposit(request_id, actor)
    raise_rental_at_checkout(request_id, actor)
    return deposit


def raise_deposit(request_id, actor):
    """Post-commit: raise (or find) the deposit for a loan that was just issued."""
    request = HardwareRequest.objects.select_related("makerspace").filter(pk=request_id).first()
    if request is None or request.status not in ACTIVE_LOAN_STATUSES:
        return None
    with charge_stage(request, actor, "issue", Payment.SubjectType.LOAN_DEPOSIT):
        if loans_enabled(request.makerspace) and not fee_exempt(request):
            priced = deposit_quote(request)
            if priced.total > 0:
                return _deposit(request, actor, priced)
    return None


@transaction.atomic
def _deposit(request, actor, priced):
    lock_makerspace(request.makerspace_id, role="write", no_key=True)
    # The issue gate runs before evidence IO, so its request snapshot can race a pickup close.
    status = HardwareRequest.objects.select_for_update(no_key=True).filter(
        pk=request.pk, makerspace_id=request.makerspace_id,
    ).values_list("status", flat=True).first()
    if status not in (HardwareRequest.Status.ACCEPTED, HardwareRequest.Status.ISSUED,
                      HardwareRequest.Status.PARTIALLY_RETURNED):
        return None
    payment, created = _get_or_create(
        request, Payment.SubjectType.LOAN_DEPOSIT, priced, actor, f"Loan deposit - request #{request.pk}",
    )
    if created:
        audit.record(
            actor, "loan.deposit_raised", makerspace=request.makerspace, target=request,
            meta={"request_id": request.pk, "payment_id": payment.pk, "amount": str(payment.amount),
                  "currency": payment.currency,
                  "units": [{"quantity": str(line.quantity), "basis": line.detail.get("basis")}
                            for line in priced.lines]},
        )
        notifications.notify_loan_charge(request, "deposit_raised", payment)
    if payment.status == Payment.Status.PENDING:
        _schedule_checkout(payment)
    return payment


def raise_rental_at_checkout(request_id, actor):
    from apps.hardware_requests.loan_charges_rental import raise_rental

    request = HardwareRequest.objects.select_related("makerspace").filter(pk=request_id).first()
    if request is None or request.status not in ACTIVE_LOAN_STATUSES:
        return None
    with charge_stage(request, actor, "issue", Payment.SubjectType.LOAN_RENTAL):
        return raise_rental(request, actor, at="checkout")
    return None


@contextmanager
def charge_stage(request, actor, stage, subject_type):
    from rest_framework.exceptions import NotFound
    from apps.audit.models import AuditLog
    from apps.tenant_migration.gate_errors import SourceMigrationGateError

    facts = {"request_id": request.pk, "stage": stage, "subject_type": subject_type}
    marker = dict(makerspace_id=request.makerspace_id, target_type=request._meta.label_lower,
                  target_id=str(request.pk), meta__contains=facts)
    try:
        with transaction.atomic():
            yield
            if (loans_enabled(request.makerspace) and not fee_exempt(request)
                    and not AuditLog.objects.filter(action="loan.charge_checked", **marker).exists()):
                lock_makerspaces((request.makerspace_id,), role="write")
                audit.record(actor, "loan.charge_checked", makerspace=request.makerspace, target=request, meta=facts)
    except Exception:
        logger.exception("loan_charge_failed", extra=facts)
        try:
            with transaction.atomic():
                lock_makerspaces((request.makerspace_id,), role="write")
                audit.record(actor, "loan.charge_failed", makerspace=request.makerspace, target=request, meta=facts)
                if stage in ("return", "pickup_close"):
                    audit.record(actor, "loan.close_charges_failed", makerspace=request.makerspace,
                                 target=request, meta=facts)
        except (NotFound, SourceMigrationGateError):
            # The unchanged charge state is picked up after the source can admit writes.
            return
