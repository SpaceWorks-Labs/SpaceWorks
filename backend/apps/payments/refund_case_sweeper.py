"""Recover missed charge releases and refund cases under tenant and payment locks.

Pending registration and booking charges can be released regardless of age. The
existing refund-case watermark still governs new assessments of settled charges.
Booking refund cases for settled charges commit with the cancellation (BK-0).
"""

import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.accounts import rbac
from apps.makerspaces.models import Makerspace
from apps.payments.checkout_subject import cancelled_bookings, cancelled_registrations
from apps.payments import unplaced_checkout
from apps.payments.models import Payment, RefundCase
from apps.payments.reconciliation import cancel_pending
from apps.payments.refund_case_money import cancellation_assessed
from apps.payments.refund_policy import assess, refundable_balance, round_down
from apps.payments.refund_cancellation import record_pending_release_failure
from apps.payments.refund_step_notice import step_failed
from apps.tenant_migration.gate_runtime import fanout_tenant_write
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.operations.cloud_jobs import rotation

logger = logging.getLogger(__name__)
LOOKBACK = timedelta(days=7)
#: The migration that introduced refund cases. Its apply time is the deploy watermark.
WATERMARK_MIGRATION = ("payments", "0023_refund_cases")


def deploy_watermark():
    """When refund cases were installed on this deployment (decision 72).

    The sweep never looks before it, so the first deploy does not back-fill cases for
    cancellations that happened while the feature did not exist. Django records the
    apply time in `django_migrations` once, durably, and a restore or tenant import
    does not move it. None (no record) means the sweep does nothing: fail closed.
    """
    from django.db.migrations.recorder import MigrationRecorder
    app, name = WATERMARK_MIGRATION
    return MigrationRecorder.Migration.objects.filter(app=app, name=name).values_list("applied", flat=True).first()


def sweep_since(now):
    watermark = deploy_watermark()
    return None if watermark is None else max(now - LOOKBACK, watermark)


def missed_registration_cases(space, *, since):
    """`(registration, reason_code)` for cancelled and rejected registrations that paid something themselves: their own
    charge, a paid ticket change, or both. `still_owed` then says whether anything was missed."""
    from apps.events.models import Event, EventOrder, EventRegistration
    from apps.events.refund_sweep import rejected_at

    single = EventRegistration.objects.filter(event__makerspace=space, order_seat__isnull=True).filter(
        Q(pk__in=Payment.objects.filter(
            makerspace=space, subject_type=Payment.SubjectType.EVENT_REGISTRATION,
            status__in=PAID_PAYMENT_STATUSES).values("subject_id"))
        | Q(pk__in=EventOrder.objects.filter(
            makerspace=space, kind=EventOrder.Kind.TYPE_CHANGE, status=EventOrder.Status.PAID,
            source_registration__isnull=False).values("source_registration_id")),
    ).select_related("event__makerspace").order_by("pk")
    standing = single.filter(event__status=Event.Status.CANCELLED, event__updated_at__gte=since).exclude(
        status__in=(EventRegistration.Status.CANCELLED, EventRegistration.Status.REJECTED))
    member_cancelled = single.filter(status=EventRegistration.Status.CANCELLED, cancelled_at__gte=since)
    times = rejected_at(space, since)
    rejected = list(single.filter(status=EventRegistration.Status.REJECTED, pk__in=list(times)))
    for row in rejected:
        row.cancelled_at = row.cancelled_at or times[row.pk]
    return [*((row, RefundCase.ReasonCode.EVENT_CANCELLED) for row in standing),
            *((row, RefundCase.ReasonCode.REGISTRATION_CANCELLED) for row in (*member_cancelled, *rejected))]


def _in_turn(space, limit, counts, find):
    """What `find()` lists, in this run's order. A search that fails is counted and leaves the rest its turn."""
    try:
        return rotation.hourly(list(find()), limit)
    except Exception as exc:
        counts["failed"] += 1
        logger.error("refund_sweep_search_failed", extra={
            "makerspace_id": getattr(space, "pk", None), "failure_type": type(exc).__name__})
        return []


def _rebuild_registration_cases(space, *, since, limit, counts):
    """Ask the cancellation's own function again (backend-B14-r7 F1, F5)."""
    from apps.events.orders_give_back import cancelled_place, still_owed

    attempted = 0
    for registration, reason in _in_turn(
            space, limit, counts, lambda: missed_registration_cases(space, since=since)):
        if attempted >= limit:
            break
        try:
            # A place that is owed nothing leaves no marker and is found again every run, so it
            # must not use up the run's limit.
            if not still_owed(registration, reason_code=reason)[0]:
                counts["skipped"] += 1
                continue
            attempted += 1
            opened = cancelled_place(registration, actor=None, reason_code=reason)
            counts["opened" if opened else "skipped"] += 1
        except Exception as exc:
            counts["failed"] += 1
            logger.error("refund_case_rebuild_failed", extra={
                "registration_id": registration.pk, "failure_type": type(exc).__name__})
            step_failed(space, registration_id=registration.pk)


def _repeat_steps(space, searches, *, since, limit, counts):
    """Refund steps that failed or never ran; each search yields `(charge, work)` for one kind of them."""
    for steps in searches:
        for (subject_type, subject_id), work in _in_turn(
                space, limit, counts, lambda steps=steps: steps(space, since=since))[:limit]:
            try:
                counts["opened" if work() else "skipped"] += 1
            except Exception as exc:
                counts["failed"] += 1
                logger.error("refund_step_repeat_failed", extra={
                    "makerspace_id": space.pk, "subject_type": subject_type, "subject_id": subject_id,
                    "failure_type": type(exc).__name__})
                step_failed(space, subject_type=subject_type, subject_id=subject_id)


def missed_membership_cases(space, *, since):
    """Paid term charges of recently cancelled terms -- the term's own renewal and the one
    that bought it -- whose cancellation was never put before staff."""
    from apps.audit.models import AuditLog
    from apps.makerspaces.models import MembershipTerm

    cancelled = {}
    for target_id, at in AuditLog.objects.filter(
        makerspace=space, action="membership.term_cancelled", target_type="makerspaces.membershipterm",
        created_at__gte=since,
    ).values_list("target_id", "created_at"):
        cancelled.setdefault(int(target_id), at)
    subjects = {}
    for term_id, renewed_from in MembershipTerm.objects.filter(
        pk__in=list(cancelled), status=MembershipTerm.Status.CANCELLED,
    ).values_list("pk", "renewed_from_id"):
        subjects.setdefault(term_id, cancelled[term_id])
        if renewed_from:
            subjects.setdefault(renewed_from, cancelled[term_id])
    started = [term_id for term_id in subjects if term_id in cancelled]  # #184: a staff-opened term's own charge
    payments = (Payment.objects.filter(
        Q(subject_type=Payment.SubjectType.MEMBERSHIP_TERM, subject_id__in=list(subjects))
        | Q(subject_type=Payment.SubjectType.MEMBERSHIP_TERM_START, subject_id__in=started),
        makerspace=space, status__in=PAID_PAYMENT_STATUSES,
    ).prefetch_related("refund_cases").order_by("pk"))
    # A price drop on the charge must not hide a missed cancellation.
    return [(payment, RefundCase.ReasonCode.MEMBERSHIP_CANCELLED, subjects[payment.subject_id])
            for payment in payments if not cancellation_assessed(payment)]


def missed_admission_cases(space, *, since, limit):
    from apps.makerspaces.membership_admission_payments import CLOSED_UNFULFILLED
    from apps.makerspaces.models import MembershipRequest

    admissions = MembershipRequest.objects.filter(
        makerspace=space, admission_managed=True, state__in=CLOSED_UNFULFILLED,
    )
    rows = Payment.objects.filter(
        Q(updated_at__gte=since) | Q(pk__in=admissions.filter(updated_at__gte=since).values("admission_payment_id")),
        makerspace=space, pk__in=admissions.values("admission_payment_id"),
        subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST, status__in=PAID_PAYMENT_STATUSES,
    ).exclude(refund_cases__policy_snapshot__shares__contains=[
        {"reason_code": "membership_cancelled", "unfulfilled_admission": True},
    ]).order_by("pk")
    # A charge with nothing left to refund gets no case and no marker, so it is found again every
    # run and must not use up the run's limit.
    found = []
    for payment in rows.iterator():
        if len(found) >= limit:
            break
        if round_down(refundable_balance(payment), payment.currency) > 0:
            found.append(payment)
    return found


def _open_late_membership_cases(space, *, since, limit, counts):
    """The second net for money confirmed after somebody left; the settlement opens the case itself."""
    from apps.makerspaces.membership_left_charges import late_money, open_case_for_late_money

    opened = 0
    for payment_id in late_money(space, since=since).values_list("pk", flat=True):
        if opened >= limit:
            break
        try:
            if open_case_for_late_money(payment_id):
                opened += 1
                counts["opened"] += 1
        except Exception:
            counts["failed"] += 1
            logger.exception("membership_late_money_rebuild_failed", extra={"payment_id": payment_id})
            step_failed(space, pk=payment_id)


def _release_cancelled_charges(space, *, limit, counts, events_live, bookings_live):
    subjects = Q(pk__in=[])
    if events_live:
        unplaced_checkout.sweep(space, counts)
        subjects |= Q(subject_type=Payment.SubjectType.EVENT_REGISTRATION,
                      subject_id__in=cancelled_registrations(space.pk).values("pk"))
    if bookings_live:
        subjects |= Q(subject_type=Payment.SubjectType.BOOKING,
                      subject_id__in=cancelled_bookings(space.pk).values("pk"))
    # In turn: a charge the provider will not release stays pending and must not hide the later ones.
    rows = Payment.objects.filter(subjects, makerspace=space, status=Payment.Status.PENDING)
    ids = rotation.take(rows, f"release-cancelled:{space.pk}", limit)
    pending = list(Payment.objects.filter(pk__in=ids).order_by("pk").values_list("subject_type", "subject_id"))
    for subject_type, subject_id in pending:
        params = dict(makerspace=space, subject_type=subject_type, subject_id=subject_id, actor=None)
        try:
            payment = cancel_pending(**params, pending_only=True)
            if payment is not None:
                counts["released" if payment.status == Payment.Status.CANCELED else "failed"] += 1
        except Exception:
            counts["failed"] += 1
            record_pending_release_failure(**params)
            logger.exception("payment_release_retry_failed", extra={
                "subject_type": subject_type, "subject_id": subject_id, "makerspace_id": space.pk,
            })


def rebuild_missed_refund_cases(*, makerspace_id=None, limit=200, now=None):
    from apps.separability.tombstones import app_is_tombstoned
    from apps.payments.services_refund_cases import open_due_case

    counts = {"opened": 0, "skipped": 0, "failed": 0, "released": 0}
    from apps.hardware_requests.tasks_loans import sweep_missing_loan_charges
    sweep_missing_loan_charges(now=now, limit=limit, makerspace_id=makerspace_id)
    events_live = not app_is_tombstoned("events")
    bookings_live = not app_is_tombstoned("bookings")
    since = sweep_since(now or timezone.now())
    spaces = rbac.scope_for_scheduled_work(Makerspace.objects.all(), field="pk").order_by("pk")
    if makerspace_id is not None:
        spaces = spaces.filter(pk=makerspace_id)
    for space in spaces.iterator(chunk_size=100):
        try:
            with fanout_tenant_write(space.pk, operation="rebuild_refund_cases", counts=counts) as allowed:
                if not allowed:
                    continue
                _release_cancelled_charges(space, limit=limit, counts=counts, events_live=events_live, bookings_live=bookings_live)
                from apps.payments.refund_membership_term import retry_term_ends
                retry_term_ends(space, limit=limit)
                from apps.payments.donations.tasks import sweep_paid_donations
                sweep_paid_donations(space, limit=limit)
                if not app_is_tombstoned("procurement"):
                    from apps.procurement.auto_drafts import sweep_auto_drafts
                    with fanout_tenant_write(space.pk, operation="procurement_auto_drafts", counts={}) as purchasing:
                        if purchasing:
                            sweep_auto_drafts(space, limit=limit)
                if since is None:
                    continue
                from apps.makerspaces.membership_admission_payments import open_admission_refund

                for payment in missed_admission_cases(space, since=since, limit=limit):
                    try:
                        case = open_admission_refund(payment)
                        counts["opened" if case else "skipped"] += 1
                    except Exception:
                        counts["failed"] += 1
                        logger.exception("membership_admission_refund_rebuild_failed", extra={"payment_id": payment.pk})
                        step_failed(space, pk=payment.pk)
                _open_late_membership_cases(space, since=since, limit=limit, counts=counts)
                if events_live:
                    from apps.events import refund_sweep
                    _rebuild_registration_cases(space, since=since, limit=limit, counts=counts)
                    _repeat_steps(space, (refund_sweep.order_steps, refund_sweep.programme_steps),
                                  since=since, limit=limit, counts=counts)
                if not app_is_tombstoned("machines"):
                    from apps.machines.job_refund_sweep import job_steps
                    _repeat_steps(space, (job_steps,), since=since, limit=limit, counts=counts)
                attempted = 0
                for payment, reason, at in _in_turn(
                        space, limit, counts, lambda: missed_membership_cases(space, since=since)):
                    if attempted >= limit:
                        break
                    try:
                        # A charge the policy owes nothing on leaves no marker and is found again
                        # every run, so it must not use up the run's limit.
                        if assess(payment, reason_code=reason, cancelled_at=at)[0] <= 0:
                            counts["skipped"] += 1
                            continue
                        attempted += 1
                        case = open_due_case(payment, reason_code=reason, actor=None, cancelled_at=at)
                        counts["opened" if case else "skipped"] += 1
                    except Exception as exc:
                        counts["failed"] += 1
                        logger.error("refund_case_rebuild_failed", extra={
                            "payment_id": payment.pk, "failure_type": type(exc).__name__})
                        step_failed(space, pk=payment.pk)
        except Exception as exc:
            counts["failed"] += 1
            logger.error("refund_case_rebuild_tenant_failed", extra={
                "makerspace_id": space.pk, "failure_type": type(exc).__name__})
    return counts
