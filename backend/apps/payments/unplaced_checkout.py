"""Close the hosted payment page of a charge that is kept while its person has no place.

The charge itself stays: accepting the person again asks for the same one, on a new page. The provider is only
called with no transaction open. What a request does not close (a second page, an outage) the hourly sweep does.

A payment sheet in the phone app is left alone. Its intent cannot be replaced, so cancelling it would leave the
charge unpayable after the person is accepted.
"""

import logging

from django.db import transaction
from django.db.models import Q

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.payments.checkout_expiry import forget_closed_checkout
from apps.payments.checkout_subject import unplaced_registrations
from apps.payments.models import Payment
from apps.payments.reconciliation_rail import close_rail_unlocked, try_one_close_after_commit
from apps.tenant_migration.gate_runtime import assert_write_allowed

logger = logging.getLogger(__name__)
SWEEP_LIMIT = 20  # each page can wait on the provider


def open_pages(makerspace_id):
    return Payment.objects.filter(
        Q(external_order_id__gt="") | Q(stripe_checkout_session_id__gt=""),
        makerspace_id=makerspace_id, subject_type=Payment.SubjectType.EVENT_REGISTRATION,
        subject_id__in=unplaced_registrations(makerspace_id).values("pk"),
        status=Payment.Status.PENDING, stripe_checkout_session_expired_at__isnull=True,
    ).exclude(online_rail=Payment.OnlineRail.NATIVE_PAYMENT_INTENT)


def close_after_commit(makerspace_id, registration_id, actor):
    try_one_close_after_commit(lambda: _close_for(makerspace_id, registration_id, actor))


def _close_for(makerspace_id, registration_id, actor):
    payment_id = open_pages(makerspace_id).filter(subject_id=registration_id).values_list("pk", flat=True).first()
    if payment_id is not None:
        close_page(makerspace_id, payment_id, actor)


def close_page(makerspace_id, payment_id, actor=None):
    """Whether the provider confirmed that the page is closed. Never call this with a transaction open."""
    payment = open_pages(makerspace_id).select_related("makerspace").filter(pk=payment_id).first()
    if payment is None:
        return False
    assert_write_allowed(makerspace_id)
    rail = close_rail_unlocked(payment, require_remote_close=True)
    if not rail.closed:
        logger.warning("unplaced_checkout_not_closed", extra={"payment_id": payment_id})
        return False
    _forget(rail, makerspace_id, actor)
    return True


@transaction.atomic
def _forget(rail, makerspace_id, actor):
    lock_makerspaces((makerspace_id,), role="write")
    payment = Payment.objects.select_for_update(of=("self",)).select_related("makerspace").get(
        pk=rail.payment_id, makerspace_id=makerspace_id)
    if payment.status != Payment.Status.PENDING or not rail.covers(payment):
        return  # paid, or a new page was made since
    payment.save(update_fields=[*forget_closed_checkout(payment), "updated_at"])
    audit.record(actor, "payment.checkout_expired", makerspace=payment.makerspace, target=payment,
                 meta={"reason": "no_place"})


def sweep(space, counts):
    from apps.operations.cloud_jobs import rotation

    for payment_id in rotation.take(open_pages(space.pk), f"unplaced-checkout:{space.pk}", SWEEP_LIMIT):
        try:
            counts["released" if close_page(space.pk, payment_id) else "failed"] += 1
        except Exception as exc:
            counts["failed"] += 1
            logger.error("unplaced_checkout_sweep_failed", extra={
                "payment_id": payment_id, "failure_type": type(exc).__name__})
