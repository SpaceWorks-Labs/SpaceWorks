"""Raising, recording and cancelling gifts. No function here moves money (#59).

Every gift raises ONE `Payment` (subject `donation`) through the record-first ledger seam
`create_payment`; the income then shows in the finance ledger under the `donations` domain
(#94) from the charge's own settlement, so nothing is written to the ledger twice. An online
checkout is put on top only when `payments.donations` and credentials allow it; otherwise the
gift waits for an offline `ManualSettlement` receipt (maker-checker honoured).
"""

from django.utils.translation import gettext
import logging
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from .gates import DONATIONS, PLEDGES, DonationRefused, require_fundraising_locked

from apps.audit import services as audit
from apps.payments.money import quantize_money

from .models import Donation, DonationCampaign, DonationSettings
from apps.payments.constants import PAID_PAYMENT_STATUSES

logger = logging.getLogger(__name__)


def space_currency(space):
    from apps.payments.models import MakerspacePaymentSettings

    return MakerspacePaymentSettings.for_makerspace(space).default_currency


def clean_amount(space, raw):
    try:
        amount = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError):
        raise DonationRefused(gettext("Enter an amount."), "amount_invalid", "amount") from None
    if not amount.is_finite():
        raise DonationRefused(gettext("Enter an amount."), "amount_invalid", "amount")
    minimum = DonationSettings.for_makerspace(space).minimum_amount
    if amount <= 0 or amount < minimum or amount > Decimal("9999999999.99"):
        raise DonationRefused(gettext("The smallest gift here is %(minimum)s.") % {"minimum": minimum}, "amount_below_minimum", "amount")
    currency = space_currency(space)
    if amount != quantize_money(amount, currency):
        raise DonationRefused(gettext("Enter an amount that can be paid exactly in this currency."), "amount_invalid", "amount")
    return amount


#: A signed-in giver's identical online gift inside this window is a double submit, not a second gift.
REPEAT_WINDOW_MINUTES = 10


def _pending_twin(space, donor, amount, campaign, wants):
    """The same giver's identical, still-unpaid online gift and its pending charge, or None.

    Locks the giver's account row first so two parallel submits serialize: the second one gets the
    first gift back instead of raising a second debt that would sit in "what I owe" forever.
    """
    from datetime import timedelta

    from apps.accounts.models import User
    from apps.payments.models import Payment

    User.objects.select_for_update().filter(pk=donor.account.pk).first()
    since = timezone.now() - timedelta(minutes=REPEAT_WINDOW_MINUTES)
    twin = Donation.objects.filter(
        makerspace=space, donor=donor.account, source=Donation.Source.ONLINE, status=Donation.Status.PENDING,
        pledge__isnull=True, amount=amount, campaign=campaign, wants_tax_receipt=bool(wants),
        created_at__gte=since).order_by("-pk").first()
    if twin is None:
        return None
    payment = Payment.objects.filter(makerspace=space, subject_type=Payment.SubjectType.DONATION,
                                     subject_id=twin.pk, status=Payment.Status.PENDING).first()
    return (twin, payment) if payment is not None else None


def open_campaign(space, campaign_id, *, staff=False):
    """The campaign or fund a gift goes to, or None. Donors only reach live, public ones."""
    if not campaign_id:
        return None
    campaign = DonationCampaign.objects.filter(pk=campaign_id, makerspace=space).first()
    now = timezone.now()
    if campaign is None or (not staff and (
            not campaign.is_active or not campaign.is_public
            or (campaign.starts_at and campaign.starts_at > now) or (campaign.ends_at and campaign.ends_at <= now))):
        raise DonationRefused(gettext("This campaign is not open for gifts."), "campaign_closed", "campaign")
    return campaign


def prior_gift(space, key):
    """The `(donation, payment)` a give with this Idempotency-Key already created here, or None (P2-F11).

    The key lives in the `donation.created` audit row (`hardware_requests.submission_idempotency`
    fingerprints, like volunteer hours), so no new column is needed. The same key with a different
    intent is a 409 `idempotency_key_reused`, never a second gift.
    """
    from apps.audit.models import AuditLog
    from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused
    from apps.payments.models import Payment

    row = AuditLog.objects.filter(makerspace=space, action="donation.created",
                                  meta__idempotency_key_fingerprint=key.key).first()
    if row is None:
        return None
    if row.meta.get("idempotency_payload_fingerprint") != key.payload:
        raise IdempotencyKeyReused()
    donation = Donation.objects.filter(pk=row.meta.get("donation_id"), makerspace=space).first()
    payment = Payment.objects.filter(makerspace=space, pk=row.meta.get("payment_id")).first()
    return (donation, payment) if donation is not None and payment is not None else None


@transaction.atomic
def create_gift(space, donor, *, amount, campaign=None, note="", tax=(False, "", ""),
                source=Donation.Source.ONLINE, pledge=None, period_start=None, actor=None, tax_detail=None,
                recognize=False, key=None):
    """One gift and its charge. Returns `(donation, payment)`; `key` replays an earlier keyed give."""
    from apps.payments.models import Payment
    from apps.payments.services import create_payment
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    assert_write_allowed(space.pk)
    # Different donors must share the check-and-insert reservation, not only
    # their individual double-submit locks. Keep it through Payment creation.
    space = require_fundraising_locked(space, PLEDGES if pledge is not None else DONATIONS,
                                       money=True, tax=tax if source != Donation.Source.PLEDGE or tax_detail is None else None)
    if key is not None:
        # Re-checked under the space lock: a concurrent retry gets the first gift back.
        prior = prior_gift(space, key)
        if prior is not None:
            return prior
    wants, pan, address = tax
    if source == Donation.Source.ONLINE and pledge is None and donor.account is not None:
        twin = _pending_twin(space, donor, amount, campaign, wants)
        if twin is not None:
            return twin
    if wants and tax_detail is None and (pan or address):
        tax_detail = tax_detail_for(space, pan, address)
    if source == Donation.Source.ONLINE and pledge is None:
        from apps.managed_hosting.space_quotas import require_payment_capacity
        require_payment_capacity(space, amount, space_currency(space))
    donation = Donation(
        makerspace=space, campaign=campaign, pledge=pledge, period_start=period_start, donor=donor.account,
        donor_name=donor.name, donor_email=donor.email, donor_note=(note or "").strip()[:500], amount=amount,
        currency=space_currency(space), source=source, wants_tax_receipt=wants, tax_detail=tax_detail,
        recognize_publicly=bool(recognize), created_by=actor or donor.actor)
    donation.save()
    label = f"Donation: {campaign.name}" if campaign else f"Donation to {space.name}"
    payment = create_payment(
        makerspace=space, subject_type=Payment.SubjectType.DONATION, subject_id=donation.pk, member=donor.account,
        amount=amount, currency=donation.currency, created_by=actor or donor.actor, subject_label=label[:255])
    # A literal meta, so the audit presentation catalogue can check every key; the two fingerprints
    # are None for an unkeyed gift (pledge periods) and for every row written before them.
    audit.record(actor or donor.account, "donation.created", makerspace=space, target=donation, meta={
        "donation_id": donation.pk, "payment_id": payment.pk, "amount": str(amount), "currency": donation.currency,
        "source": source, "campaign_id": getattr(campaign, "pk", None), "pledge_id": getattr(pledge, "pk", None),
        "guest": donor.is_guest, "tax_receipt_requested": wants,
        "idempotency_key_fingerprint": key.key if key is not None else None,
        "idempotency_payload_fingerprint": key.payload if key is not None else None})
    return donation, payment


@transaction.atomic
def tax_detail_for(space, pan, address):
    """The giver's 80G identity. Its PAN is a mandatory encrypted field: the caller holds the tenant
    key, prepared outside any transaction (`gates.tax_key`)."""
    from .models import DonorTaxDetail

    space = require_fundraising_locked(space, money=True, tax=(True, pan, address))
    row = DonorTaxDetail(makerspace=space, pan=pan, address=address)
    row.save()
    return row


def checkout_url(payment):
    """A hosted checkout for the gift's charge, or "" when the rail is off or failed (debt kept).

    Without the fundraising lock: it stops every write of the space, and the provider may take seconds.
    `create_checkout_url` checks the switches again under its own shared lock.
    """
    from apps.makerspaces.models import Makerspace
    from apps.payments.availability import online_payments_enabled
    from apps.payments.services import create_checkout_url

    space = Makerspace.objects.get(pk=payment.makerspace_id)
    if payment.status != "pending" or not online_payments_enabled(space, "donations"):
        return ""
    try:
        return create_checkout_url(payment.pk) or ""
    except Exception:  # noqa: BLE001 - a provider failure never loses the recorded gift
        logger.warning("donation_checkout_failed", extra={"payment_id": payment.pk})
        return ""


def record_desk_gift(space, donor, *, actor, amount, settlement, campaign=None, note="", tax=(False, "", ""),
                     recognize=False, key=None):
    """Staff record a gift received in person: the charge plus its offline receipt, in one go. `key` books it once."""
    from apps.payments.models import Payment
    from apps.payments.reconciliation import reconcile_payments

    with transaction.atomic():
        # Full strength at once: settling offline below takes the row FOR UPDATE and cannot upgrade a weaker hold.
        space = require_fundraising_locked(space, money=True, tax=tax, no_key=False)
        donation, payment = create_gift(space, donor, amount=amount, campaign=campaign, note=note, tax=tax,
                                        source=Donation.Source.DESK, actor=actor, recognize=recognize, key=key)
        reconcile_payments(actor=actor, makerspace_id=space.pk, payment_ids=[payment.pk],
                           target_status=Payment.Status.PAID_OFFLINE, settlement=settlement)
    donation.refresh_from_db()
    return donation


@transaction.atomic
def cancel_gift(donation, *, actor, reason=""):
    """Cancel a gift still waiting for payment. A received gift goes back only through a case."""
    from apps.payments.reconciliation import cancel_pending

    require_fundraising_locked(donation.makerspace_id)
    locked = Donation.objects.select_for_update().get(pk=donation.pk)
    if locked.status == Donation.Status.PAID:
        return locked
    if locked.status != Donation.Status.PENDING:
        raise DonationRefused(gettext("Only a gift waiting for payment can be cancelled."), "donation_not_pending")
    payment = cancel_pending(makerspace=locked.makerspace, subject_type="donation", subject_id=locked.pk, actor=actor)
    if payment is not None and payment.status in PAID_PAYMENT_STATUSES:
        from apps.payments.models import RefundCase
        from apps.payments.services_refund_partial import add_due_share
        from .settlement import mark_gift

        received = mark_gift(locked.pk, payment.status)
        add_due_share(payment, amount=payment.amount, reason_code=RefundCase.ReasonCode.DONATION_RETURNED, actor=actor)
        return received
    locked.status, locked.cancelled_at = Donation.Status.CANCELLED, timezone.now()
    locked.save(update_fields=["status", "cancelled_at"])
    audit.record(actor, "donation.cancelled", makerspace=locked.makerspace, target=locked,
                 meta={"donation_id": locked.pk, "reason_given": bool(reason)})
    return locked
