"""Lane L18 beat tasks, registered in the cloud-jobs catalogue (the free tick, X-7).

* `raise_pledges_task` -- a bounded batch of pledges whose period is due raises its gift and
  charge (idempotent per period) and reminds the giver.
* `remind_perks_task` -- sponsor perks due within a week and not fulfilled tell staff once.
Both skip spaces whose switch is off, so switching off stops the jobs and keeps the data, and
closed (archived or paused) spaces, whose rows wait for reopening without filling the batch.
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from apps.makerspaces.local_time import to_local
from apps.operations.cloud_jobs import bounded, rotation
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
PERK_NOTICE_DAYS = 7


def sweep_paid_donations(space, *, limit=100):
    """Recover post-commit settlement for received gifts and sponsorship charges."""
    from django.db.models import CharField, Exists, OuterRef, Q
    from django.db.models.functions import Cast

    from apps.audit.models import AuditLog
    from apps.payments.models import Payment
    from apps.tenant_migration.space_history import here_since
    from .models import Donation, SponsorshipCharge
    from .settlement import resume_settlement

    pending = Donation.objects.filter(makerspace=space, status=Donation.Status.PENDING).values("pk")
    sponsor_charges = SponsorshipCharge.objects.filter(makerspace=space).values("pk")
    sponsor_done = AuditLog.objects.filter(
        makerspace=space, target_type=SponsorshipCharge._meta.label_lower, action="sponsor.charge_paid",
        target_id=Cast(OuterRef("subject_id"), CharField()),
    )
    backoff = AuditLog.objects.filter(
        makerspace=space, target_type=Payment._meta.label_lower, action="donation.settlement_failed",
        target_id=Cast(OuterRef("pk"), CharField()), created_at__gt=timezone.now() - timedelta(minutes=15),
    )
    # Whether a sponsor charge was settled is only in the log, which a move or a restore may leave incomplete.
    here = here_since(space)
    fresh = Q() if here is None else Q(updated_at__gte=here)
    payments = Payment.objects.filter(makerspace=space, status__in=PAID_PAYMENT_STATUSES).filter(
        Q(subject_type=Payment.SubjectType.DONATION, subject_id__in=pending)
        | (Q(subject_type=Payment.SubjectType.SPONSORSHIP, subject_id__in=sponsor_charges)
           & fresh & ~Exists(sponsor_done)),
    ).exclude(Exists(backoff)).order_by("pk")
    for payment in bounded.page(payments[:limit], f"paid-donations:{space.pk}"):
        resume_settlement(payment)


def _local_candidates(source, finder, limit, turn=""):
    """Keep discovery and execution on the same tenant day, with one batch budget.

    `turn` names the sweep whose runs begin with a different local day each time, so one day's
    rows that keep failing never use up the budget of the others.
    """
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.makerspaces.servability import servable_queryset

    now, days = timezone.now(), {}
    # A closed space refuses the write, so its oldest due rows would come back and fill every batch.
    spaces = servable_queryset(Makerspace.objects.filter(pk__in=live_space_ids(source))).only(
        "pk", "timezone").order_by("pk")
    for space in spaces.iterator():
        bounded.check()
        today = to_local(space, now).date()
        days.setdefault(today, []).append(space.pk)
    candidates, groups = [], sorted(days.items())
    first = rotation.shift(turn, len(groups)) if turn else 0
    for today, space_ids in groups[first:] + groups[:first]:
        bounded.check()
        remaining = limit - len(candidates)
        if remaining <= 0:
            break
        candidates.extend((pk, today) for pk in finder(remaining, today, makerspace_ids=space_ids))
    return candidates


@shared_task
def raise_pledges_task(limit=100):
    from .pledges import due_pledge_ids, raise_one

    done = 0
    candidates = _local_candidates("finance.recurring_donations", due_pledge_ids, bounded.rows(limit),
                                   turn="donation-pledge-day")
    for pledge_id, today in bounded.items(candidates):
        try:
            done += bool(raise_one(pledge_id, today))
        except Exception as exc:  # noqa: BLE001 - one bad pledge never stops the batch
            note_failure("payments.raise_pledges_task", exc)
            logger.warning("pledge_raise_failed", extra={"pledge_id": pledge_id, "failure_type": type(exc).__name__})
    return done


def _due_perks(today):
    from .models import SponsorPerk

    return SponsorPerk.objects.filter(
        sponsor__isnull=False, sponsor__archived_at__isnull=True, fulfilled_at__isnull=True, reminded_on__isnull=True,
        due_on__isnull=False, due_on__lte=today + timedelta(days=PERK_NOTICE_DAYS),
    )


def due_perk_ids(limit, today, *, makerspace_ids=None):
    from apps.makerspaces.scheduled_scope import live_space_ids
    from .pledges import day_label

    live = live_space_ids("finance.sponsors")
    scope = live if makerspace_ids is None else live.intersection(makerspace_ids)
    return rotation.take(_due_perks(today).filter(makerspace_id__in=scope), day_label("sponsor-perk", today), limit)


def remind_perk(perk_id, today):
    from apps.makerspaces.platform import feature_enabled
    from .gates import SPONSORS, donation_write

    from .models import SponsorPerk
    from .notices import notify_perk_due

    perk = SponsorPerk.objects.select_related("makerspace").filter(pk=perk_id).first()
    if perk is None or not feature_enabled(perk.makerspace, "finance.sponsors"):
        return False
    with donation_write(perk.makerspace_id, SPONSORS):
        current = _due_perks(today).filter(pk=perk.pk, makerspace_id=perk.makerspace_id).select_for_update(
            of=("self",),
        ).first()
        if current is None:
            return False
        current.reminded_on = today
        current.save(update_fields=["reminded_on"])
        notify_perk_due(current)
    return True


@shared_task
def remind_perks_task(limit=100):
    done = 0
    candidates = _local_candidates("finance.sponsors", due_perk_ids, bounded.rows(limit), turn="sponsor-perk-day")
    for perk_id, today in bounded.items(candidates):
        try:
            done += remind_perk(perk_id, today)
        except Exception as exc:  # noqa: BLE001
            note_failure("payments.remind_perks_task", exc)
            logger.warning("perk_reminder_failed", extra={"perk_id": perk_id, "failure_type": type(exc).__name__})
    return done
