"""Decision 223: what happens to a pass after it is issued.

* `stamp_waiver` -- the holder (or staff at the desk, with an explicit flag) records acceptance of
  the CURRENT waiver; the all-or-none triple is written together.
* `revoke_pass` -- staff, or the sponsor of their own guest. A paid day pass opens a refund case
  through `cancel_or_hold`; a pending charge is cancelled.
* `expire_due_passes` -- flips stored status once the window has ended. Reading never depends on
  it (`active_pass_for` checks the window), so a missed sweep cannot unlock anything.
* `mark_converted` -- called when the holder becomes a member (decision 223(k) join funnel).
"""
import logging

from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.lock_order import lock_related_makerspaces, lock_makerspaces
from apps.audit import services as audit
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.makerspaces.models import GuestPass, MakerspaceWaiver
from apps.payments.constants import PAID_PAYMENT_STATUSES

logger = logging.getLogger(__name__)


class WaiverChanged(GuestPassError):
    """409: the waiver the person read is not the one now active (line-web-02-r3 F8, P7-F11). The body carries
    the current waiver in the `/member/makerspaces/<id>/waiver` shape so the screen can show it in place."""

    def __init__(self, waiver):
        super().__init__("waiver_changed", gettext("The waiver changed since you read it. Read the new text and accept again."),
                         status_code=409)
        self.detail["waiver"] = {"has_waiver": True, "body": waiver.body, "version": waiver.version}


def stamp_waiver(actor, guest_pass, *, at_desk=False, now=None, read_version=None):
    """Record acceptance of the active waiver on the pass. `at_desk` means staff witnessed it (audited).
    `read_version` is the version the person read; when it is not the active one nothing is stamped (409)."""
    now = now or timezone.now()
    with transaction.atomic():
        lock_makerspaces((guest_pass.makerspace_id,), role="write")
        row = GuestPass.objects.select_for_update().get(pk=guest_pass.pk)
        if row.status not in GuestPass.LIVE_STATUSES:
            raise GuestPassError("pass_not_live", gettext("This pass can no longer be updated."))
        waiver = MakerspaceWaiver.objects.filter(makerspace_id=row.makerspace_id, is_active=True).first()
        if waiver is None:
            raise GuestPassError("no_waiver_published", gettext("This space has no waiver to accept."))
        if read_version and read_version != waiver.version:
            raise WaiverChanged(waiver)
        row.accepted_waiver, row.waiver_version, row.waiver_accepted_at = waiver, waiver.version, now
        row.save(update_fields=["accepted_waiver", "waiver_version", "waiver_accepted_at"])
        # Ids and the version only: the waiver body never enters the audit log.
        audit.record(actor, "membership.guest_pass_waiver_stamped", makerspace=row.makerspace, target=row,
                     meta={"waiver_version": waiver.version, "at_desk": bool(at_desk)})
    return row


def revoke_pass(actor, guest_pass, reason=""):
    from apps.payments.models import Payment, RefundCase
    from apps.payments.refund_cancellation import cancel_or_hold

    now = timezone.now()
    with transaction.atomic():
        lock_makerspaces((guest_pass.makerspace_id,), role="write", serialize=True)
        row = GuestPass.objects.select_for_update(of=("self",)).select_related("makerspace", "product").get(pk=guest_pass.pk)
        if row.status not in GuestPass.LIVE_STATUSES:
            raise GuestPassError("pass_not_live", gettext("This pass is already closed."))
        row.status, row.revoked_by, row.revoked_at = GuestPass.Status.REVOKED, actor, now
        row.revoked_reason = (reason or "")[:255]
        row.save(update_fields=["status", "revoked_by", "revoked_at", "revoked_reason"])
        refund_opened = False
        if row.kind == GuestPass.Kind.DAY:  # priced = a charge exists; cancel_or_hold no-ops without one
            payment = cancel_or_hold(makerspace=row.makerspace, subject_type=Payment.SubjectType.GUEST_PASS,
                                     subject_id=row.pk, actor=actor,
                                     reason_code=RefundCase.ReasonCode.STAFF_CANCELLED, cancelled_at=now)
            refund_opened = payment is not None and payment.status in PAID_PAYMENT_STATUSES
        # The free-text reason stays on the row (staff-only); the audit log carries ids only.
        audit.record(actor, "membership.guest_pass_revoked", makerspace=row.makerspace, target=row,
                     meta={"kind": row.kind, "refund_opened": refund_opened})
    return row


DAY_PASS_PAY_WINDOW = timedelta(minutes=30)


def day_pass_pay_window_due(now, *, makerspace_id=None):
    from apps.payments.models import Payment

    rows = Payment.objects.filter(subject_type=Payment.SubjectType.GUEST_PASS, status=Payment.Status.PENDING,
                                  created_at__lte=now - DAY_PASS_PAY_WINDOW)
    if makerspace_id is not None:
        rows = rows.filter(makerspace_id=makerspace_id)
    return rows


def _void_unpaid_day_charge(row, now):
    """An expired, never-settled day pass keeps no debt (spec S6). Settled money is never touched here:
    `cancel_or_hold` only voids a PENDING row, and a settled one is left alone (the pass was used)."""
    if row.kind != GuestPass.Kind.DAY:
        return False
    from apps.payments.models import Payment
    from apps.payments.refund_cancellation import cancel_pending
    payment = Payment.objects.select_for_update().filter(makerspace_id=row.makerspace_id, subject_id=row.pk,
                                     subject_type=Payment.SubjectType.GUEST_PASS).first()
    if payment is None or payment.status != Payment.Status.PENDING:
        return False
    if row.valid_until > now and payment.created_at + DAY_PASS_PAY_WINDOW > now:
        return False
    payment = cancel_pending(makerspace=row.makerspace, subject_type=Payment.SubjectType.GUEST_PASS,
                             subject_id=row.pk, actor=None)
    return payment is not None and payment.status == Payment.Status.CANCELED


@transaction.atomic
def _expire_pass(row_id, now):
    row = lock_related_makerspaces(
        GuestPass.objects.select_related('makerspace')
        .filter(pk=row_id), role="write", no_key=True,  # a sale already holds the space this way
    ).select_for_update(of=('self',)).get()
    if row.status not in GuestPass.LIVE_STATUSES:
        return False
    voided = _void_unpaid_day_charge(row, now)
    if row.valid_until > now and not voided:
        return False
    row.status = GuestPass.Status.EXPIRED
    row.save(update_fields=["status"])
    audit.record(None, "membership.guest_pass_expired", makerspace=row.makerspace, target=row,
                 meta={"charge_voided": voided})
    return True


def expire_due_passes(makerspace=None, now=None, *, pass_date=None):
    """Close ended passes and day-pass checkouts whose payment window elapsed."""
    now = now or timezone.now()
    from django.db.models import Exists, OuterRef

    unpaid = day_pass_pay_window_due(now, makerspace_id=getattr(makerspace, "pk", None)).filter(
        makerspace_id=OuterRef("makerspace_id"), subject_id=OuterRef("pk"),
    )
    due = GuestPass.objects.filter(status__in=GuestPass.LIVE_STATUSES).filter(
        Q(valid_until__lte=now) | (Q(kind=GuestPass.Kind.DAY) & Exists(unpaid)),
    )
    if makerspace is not None:
        due = due.filter(makerspace=makerspace)
    if pass_date is not None:
        due = due.filter(kind=GuestPass.Kind.DAY, pass_date=pass_date)
    due = due.order_by("pk").values_list("pk", flat=True)
    count = 0
    for row_id in list(due[:500] if pass_date is None else due):
        try:
            count += _expire_pass(row_id, now)
        except Exception:
            if pass_date is not None:
                raise
            # The scheduled sweep: a pass that keeps failing must not stop the later ones, nor the space's notices.
            logger.exception("guest_pass_expiry_failed", extra={"guest_pass_id": row_id})
    return count


def mark_converted(membership, actor=None):
    """The holder became a member: close their unconverted passes at this space as `converted`."""
    count = 0
    with transaction.atomic():
        lock_makerspaces((membership.makerspace_id,), role="write")
        rows = GuestPass.objects.select_for_update().filter(
            makerspace_id=membership.makerspace_id, holder_id=membership.user_id,
        ).exclude(status__in=(GuestPass.Status.REVOKED, GuestPass.Status.CONVERTED, GuestPass.Status.EXPIRED))
        for row in rows:
            row.status, row.converted_membership = GuestPass.Status.CONVERTED, membership
            row.save(update_fields=["status", "converted_membership"])
            audit.record(actor, "membership.guest_pass_converted", makerspace=membership.makerspace, target=row,
                         meta={"membership_id": membership.pk})
            count += 1
    return count
