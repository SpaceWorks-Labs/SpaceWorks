"""Decision 242(b): a manual payment reminder from the charge's owner, for their own area's charge.

The scheduled reminders (`reminders.py`) are the Space Manager's billing setting. This is the desk's
one-off nudge. Authority is `_require_record_authority` (the subject owner), the email is idempotent per
local day through the notification dedup key, and an account-less charge has nobody to remind.
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.payments.models import Payment
from apps.payments.pay_links import PayLinkRefused


@transaction.atomic
def send_reminder(*, actor, makerspace_id, payment_id):
    from apps.payments.reconciliation import _require_record_authority

    rows = Payment.objects.filter(pk=payment_id, makerspace_id=makerspace_id)
    payment = rows.first()
    if payment is None:
        raise NotFound(gettext("Payment not found."))
    _require_record_authority(actor, [payment])
    lock_makerspaces((makerspace_id,), role="write", for_pii=True)
    payment = rows.select_for_update(of=("self",)).select_related("makerspace", "member").first()
    if payment is None:
        raise NotFound(gettext("Payment not found."))
    if payment.status != Payment.Status.PENDING:
        raise PayLinkRefused(gettext("Only a pending charge can be reminded."), "payment_terminal")
    from apps.payments.checkout_subject import unplaced_reasons
    if unplaced_reasons([payment]):
        raise PayLinkRefused(gettext("This person has no place at the event now, so this charge cannot be paid."),
                             "payment_subject_cancelled")
    from apps.payments.outstanding import closed_text, uncollectable_ids
    if uncollectable_ids(rows):
        raise PayLinkRefused(closed_text(payment), "payment_subject_cancelled")
    if payment.member is None or not payment.member.email:
        raise PayLinkRefused(gettext("This charge has no account email to remind."), "reminder_no_recipient")
    from apps.makerspaces.local_time import to_local
    space = payment.makerspace
    # Decision 620: the reminder is the catalogue event `manual_reminder` (payments category, payer only), so the
    # payer's own channel choices and quiet hours govern it. One notice per charge per local day (the revision).
    from apps.payments.notifications import notify_payment
    notify_payment(payment, "manual_reminder", requester_only=True, occurrence=str(to_local(space, timezone.now()).date()))
    audit.record(actor, "payment.manual_reminder_sent", makerspace=space, target=payment,
                 meta={"channel": "notification"})
    return payment
