"""Recurring donations: a pledge raises one gift (and one charge) each period (#128 C-14c).

No card is stored and nothing is taken automatically: each period's charge waits for the
giver to pay it (online, or offline with a receipt), exactly like a membership renewal.
The raise is idempotent -- one gift per (pledge, period), unique in the database -- and a
period missed while the switch was off is skipped, never charged later.
"""

from django.utils.translation import gettext
import logging

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_related_makerspaces
from apps.makerspaces.local_time import to_local
from .gates import PLEDGES, DonationRefused, require_fundraising_locked

from apps.audit import services as audit

from .models import Donation, DonationPledge

logger = logging.getLogger(__name__)
STEP = {"monthly": relativedelta(months=1), "quarterly": relativedelta(months=3), "yearly": relativedelta(years=1)}


def next_period(day, interval):
    return day + STEP[interval]


@transaction.atomic
def create_pledge(space, donor, *, amount, interval, starts_on=None, campaign=None, tax=(False, "", ""),
                  idempotency_key="", request_fingerprint=""):
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    from .services import space_currency, tax_detail_for

    assert_write_allowed(space.pk)
    space = require_fundraising_locked(space, PLEDGES, money=True, tax=tax)
    if interval not in STEP:
        raise DonationRefused(gettext("Choose monthly, quarterly or yearly."), "interval_invalid", "interval")
    today = to_local(space, timezone.now()).date()
    starts_on = max(starts_on or today, today)
    wants, pan, address = tax
    pledge = DonationPledge(
        makerspace=space, campaign=campaign, donor=donor.account, donor_name=donor.name, donor_email=donor.email,
        amount=amount, currency=space_currency(space), interval=interval, starts_on=starts_on,
        next_due_on=starts_on, wants_tax_receipt=wants, tax_detail=tax_detail_for(space, pan, address) if wants else None,
        created_by=donor.actor, idempotency_key=idempotency_key, request_fingerprint=request_fingerprint)
    pledge.save()
    audit.record(donor.account, "pledge.created", makerspace=space, target=pledge, meta={
        "pledge_id": pledge.pk, "amount": str(amount), "currency": pledge.currency, "interval": interval,
        "guest": donor.is_guest, "campaign_id": getattr(campaign, "pk", None)})
    return pledge


def cancel_locked(pledge, *, actor):
    """Cancel a pledge row the caller has locked. Account deletion uses it with the switch off as well."""
    pledge.status, pledge.cancelled_at = DonationPledge.Status.CANCELLED, timezone.now()
    pledge.save(update_fields=["status", "cancelled_at", "updated_at"])
    audit.record(actor, "pledge.cancelled", makerspace=pledge.makerspace, target=pledge,
                 meta={"pledge_id": pledge.pk, "status": pledge.status})


@transaction.atomic
def change_pledge(pledge, *, actor, action, amount=None, interval=None):
    """pause / resume / cancel / update (amount, interval) -- audited `pledge.<action>`."""
    require_fundraising_locked(pledge.makerspace_id, PLEDGES)
    locked = DonationPledge.objects.select_for_update().get(pk=pledge.pk)
    if locked.status == DonationPledge.Status.CANCELLED:
        raise DonationRefused(gettext("This pledge is cancelled."), "pledge_cancelled")
    fields = ["updated_at"]
    if (action, locked.status) in (("resume", DonationPledge.Status.ACTIVE), ("pause", DonationPledge.Status.PAUSED)):
        return locked  # FLOW-MONEY: already there; a "resume" of a live pledge must not skip its due period
    if action == "cancel":
        cancel_locked(locked, actor=actor)
        return locked
    if action == "pause":
        locked.status = DonationPledge.Status.PAUSED
        fields.append("status")
    elif action == "resume":
        locked.status = DonationPledge.Status.ACTIVE
        # A resumed pledge never back-charges the periods it was paused for.
        today = to_local(locked.makerspace, timezone.now()).date()
        while locked.next_due_on < today:
            locked.next_due_on = next_period(locked.next_due_on, locked.interval)
        fields += ["status", "next_due_on"]
    elif action == "update":
        if amount is not None:
            locked.amount = amount
            fields.append("amount")
        if interval is not None:
            if interval not in STEP:
                raise DonationRefused(gettext("Choose monthly, quarterly or yearly."), "interval_invalid", "interval")
            locked.interval = interval
            fields.append("interval")
    else:
        raise DonationRefused(gettext("Unknown pledge action."), "pledge_action_invalid", "action")
    locked.save(update_fields=fields)
    if action == "pause":
        audit.record(actor, "pledge.paused", makerspace=locked.makerspace, target=locked,
                     meta={"pledge_id": locked.pk, "status": locked.status})
    elif action == "resume":
        audit.record(actor, "pledge.resumed", makerspace=locked.makerspace, target=locked,
                     meta={"pledge_id": locked.pk, "status": locked.status})
    else:
        audit.record(actor, "pledge.updated", makerspace=locked.makerspace, target=locked,
                     meta={"pledge_id": locked.pk, "status": locked.status})
    return locked


def raise_period(pledge, today):
    """Raise the gift for the pledge's due period (at most one), then advance. Returns the gift or None."""
    from .identity import Donor
    from .services import create_gift

    with transaction.atomic():
        require_fundraising_locked(pledge.makerspace_id, PLEDGES, money=True)
        locked = lock_related_makerspaces(
            DonationPledge.objects.select_related('makerspace')
            .filter(pk=pledge.pk, makerspace_id=pledge.makerspace_id), role="write", no_key=True,
        ).select_for_update(of=('self',)).get()
        if (locked.status != DonationPledge.Status.ACTIVE or locked.next_due_on > today
                or (locked.ends_on and locked.next_due_on > locked.ends_on)
                or (locked.donor and locked.donor.deletion_requested_at)):  # decision 2264: nobody left to pay
            return None
        period = locked.next_due_on
        # Missed periods (the switch was off, the job did not run) are skipped, never back-charged.
        while next_period(locked.next_due_on, locked.interval) <= today:
            locked.next_due_on = next_period(locked.next_due_on, locked.interval)
            period = locked.next_due_on
        if locked.ends_on and period > locked.ends_on:
            return None
        donor = Donor(account=locked.donor, name=locked.donor_name, email=locked.donor_email,
                      actor=locked.created_by)
        gift = None
        if not Donation.objects.filter(pledge=locked, period_start=period).exists():
            gift, _payment = create_gift(
                locked.makerspace, donor, amount=locked.amount, campaign=locked.campaign,
                tax=(locked.wants_tax_receipt, "", ""), tax_detail=locked.tax_detail,
                source=Donation.Source.PLEDGE, pledge=locked, period_start=period, actor=locked.created_by)
        locked.next_due_on = next_period(period, locked.interval)
        locked.last_reminded_on = today if gift else locked.last_reminded_on
        locked.save(update_fields=["next_due_on", "last_reminded_on", "updated_at"])
        if gift is not None:
            audit.record(None, "pledge.period_raised", makerspace=locked.makerspace, target=locked, meta={
                "pledge_id": locked.pk, "donation_id": gift.pk, "period_start": period.isoformat()})
            from .notices import notify_pledge_due
            notify_pledge_due(locked, gift)
    return gift


def day_label(name, today):
    """One run asks once per local date; neighbouring dates must not move each other's place."""
    return f"{name}:{today.toordinal() % 3}"


def due_pledge_ids(limit, today, *, makerspace_ids=None):
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.cloud_jobs import rotation
    # Off-switch spaces are left out of the page itself (#183B), so they never starve it.
    live = live_space_ids("finance.recurring_donations")
    scope = live if makerspace_ids is None else live.intersection(makerspace_ids)
    # A pledge that cannot be raised (donation money is not tracked, or it fails) stays due: take turns.
    return rotation.take(DonationPledge.objects.filter(
        status=DonationPledge.Status.ACTIVE, next_due_on__lte=today, makerspace_id__in=scope,
    ).exclude(donor__deletion_requested_at__isnull=False), day_label("donation-pledge", today), limit)


def raise_one(pledge_id, today):
    """One pledge in its own tenant write boundary, only while the space's switch is on."""
    from apps.makerspaces.platform import feature_enabled
    from apps.tenant_migration.gate_runtime import tenant_write

    from apps.payments.availability import charge_tracking_enabled

    pledge = DonationPledge.objects.select_related("makerspace").get(pk=pledge_id)
    # A period due while donation money is not tracked is skipped like one due while the
    # recurring switch is off (#184 G10): never raised, never back-charged.
    if (not feature_enabled(pledge.makerspace, "finance.recurring_donations")
            or not charge_tracking_enabled(pledge.makerspace, "donations")):
        return None
    with tenant_write(pledge.makerspace_id):
        return raise_period(pledge, today)
