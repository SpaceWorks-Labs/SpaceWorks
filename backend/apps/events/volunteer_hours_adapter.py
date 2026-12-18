"""Decision 223 (k), lane L3b: verified event-shift hours offered to the membership volunteer credit.

The events side of the adapter: core (`makerspaces`) never imports events, so this module reads the
verified contribution hours and writes PENDING `VolunteerHourEntry` rows that carry the source row id. Staff
still approve each entry in the volunteer queue; importing twice is a no-op (the source is unique per space).
Only members with an active membership at the host space are imported.
"""
from django.db import IntegrityError, transaction
from django.db.models import F, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Least
from django.utils import timezone

from apps.core.lock_order import lock_makerspace_rows
from apps.audit import services as audit
from apps.makerspaces.community_policy import volunteer_on
from apps.makerspaces.local_time import to_local
from apps.makerspaces.models import MakerspaceMembership, VolunteerHourEntry
from apps.makerspaces.platform import feature_enabled, module_enabled


def import_verified_hours(actor, makerspace):
    """Create pending entries for verified hours not yet imported. Returns how many were created."""
    if not (volunteer_on(makerspace) and module_enabled(makerspace, "events")
            and feature_enabled(makerspace, "events.volunteering")):
        return 0
    from apps.events.contributions.models_shifts import EventContributionHours
    imported = VolunteerHourEntry.objects.filter(
        makerspace=makerspace, source=VolunteerHourEntry.Source.EVENT_SHIFT, source_ref=OuterRef("pk"),
    )
    members = MakerspaceMembership.objects.filter(makerspace=makerspace, status="active").values("user_id")
    rows = (EventContributionHours.objects.filter(
        makerspace=makerspace, state__in=("verified", "adjusted"), signup__member_id__in=members)
        .annotate(imported_minutes=Subquery(imported.values("minutes")), imported_status=Subquery(imported.values("status")),
                  eligible_minutes=Least("minutes", 1440, output_field=IntegerField()))
        .filter(Q(imported_status__isnull=True, minutes__gt=0)
                | (Q(imported_status=VolunteerHourEntry.Status.PENDING) & ~Q(imported_minutes=F("eligible_minutes"))))
        .select_related("signup__member", "signup__shift").order_by("pk"))
    created = 0
    with transaction.atomic():
        # Serialise concurrent imports on the space row; the unique source constraint below is the
        # backstop, so a lost race skips the row instead of surfacing an IntegrityError as a 500.
        lock_makerspace_rows((makerspace.pk,), role="write").first()
        for hours in rows[:500]:
            signup = hours.signup
            if hours.imported_status is not None:
                reconcile_imported_hours(actor, hours)
                continue
            try:
                with transaction.atomic():
                    VolunteerHourEntry.objects.create(
                        makerspace=makerspace, member=signup.member, minutes=min(hours.minutes, 1440),
                        worked_on=to_local(makerspace, signup.shift.starts_at).date(),  # the space's own day
                        description=signup.shift.task[:200],
                        source=VolunteerHourEntry.Source.EVENT_SHIFT, source_ref=hours.pk, submitted_by=actor)
            except IntegrityError:
                continue  # already imported by a concurrent run
            created += 1
        if created:
            audit.record(actor, "membership.volunteer_hours_imported", makerspace=makerspace,
                         meta={"count": created})
    return created


def reconcile_imported_hours(actor, hours):
    """Update a pending import, or flag any reviewed credit for a separate staff decision."""
    from django.utils.translation import gettext

    entry = VolunteerHourEntry.objects.select_for_update().filter(
        makerspace_id=hours.makerspace_id, source=VolunteerHourEntry.Source.EVENT_SHIFT, source_ref=hours.pk,
    ).first()
    corrected = min(hours.minutes, 1440)
    if entry is None or entry.minutes == corrected:
        return
    previous = entry.minutes
    if entry.status != VolunteerHourEntry.Status.PENDING:
        audit.record(actor, "membership.volunteer_hours_correction_needed", makerspace=entry.makerspace,
                     target=entry, meta={"previous_minutes": previous, "corrected_minutes": corrected})
        return
    if corrected:
        entry.minutes = corrected
        entry.save(update_fields=["minutes"])
    else:
        entry.status, entry.reviewed_by, entry.reviewed_at = VolunteerHourEntry.Status.REJECTED, actor, timezone.now()
        entry.review_note = gettext("The verified shift credit was corrected to zero minutes.")
        entry.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
    audit.record(actor, "membership.volunteer_hours_corrected", makerspace=entry.makerspace, target=entry,
                 meta={"previous_minutes": previous, "corrected_minutes": corrected})
