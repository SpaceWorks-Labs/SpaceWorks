from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_domain_parent
from apps.events import services
from apps.events.exceptions import EventInvalidTransition
from apps.events.models import Event, EventSeries
from apps.events.notifications import notify_series_lifecycle
from apps.events.services_recurrence import recurrence_exhausted
from apps.events.services_calendar import calendar_series_changed
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module_locked
from .services_series_collaboration import accepted_series_tenant_ids, materialization_writes
from .services_write_boundary import event_write


def _publish_writes(series, _values):
    if series.status != EventSeries.Status.DRAFT:
        return set()
    return materialization_writes(series, accepted_series_tenant_ids(series.pk), now=timezone.now())


@event_write(permission="publish_schedule", extra_writes=_publish_writes)
def publish_series(series, *, actor):
    from apps.events.services_series import _materialize_locked, _validate

    locked = lock_domain_parent((series.makerspace_id,), EventSeries.objects.all(), role="write", strength="update").get(pk=series.pk)
    if locked.status != EventSeries.Status.DRAFT:
        raise EventInvalidTransition(gettext("Only draft series can be published."))
    _validate(locked)
    list(lock_domain_parent((locked.makerspace_id,), Event.objects.filter(series=locked), role="write", strength="update"))
    require_module_locked(locked.makerspace_id, "events")
    _materialize_locked(locked, actor=actor, now=timezone.now())
    events = list(Event.objects.filter(
        series=locked, status=Event.Status.DRAFT, ends_at__gte=timezone.now()
    ).order_by("pk"))
    from apps.managed_hosting.extra_quota_counters import month_start
    older = sum(1 for event in events if event.created_at < month_start())  # this month's drafts already count
    limits.check_quota(locked.makerspace, "events", adding=len(events), monthly_adding=older)
    now = timezone.now()
    Event.objects.filter(pk__in=[event.pk for event in events]).update(
        status=Event.Status.PUBLISHED,
        version=F("version") + 1,
        calendar_sequence=F("calendar_sequence") + 1,
        calendar_updated_at=now,
    )
    locked.status = EventSeries.Status.PUBLISHED
    locked.save(update_fields=("status", "updated_at"))
    calendar_series_changed(locked, now=now)
    audit.record(
        actor, "event.series_published", makerspace=locked.makerspace, target=locked,
        meta={"published_count": len(events)},
    )
    notify_series_lifecycle(locked, "series_published")
    return locked, len(events)


@event_write(permission="publish_schedule")
def cancel_series(series, *, actor):
    locked = lock_domain_parent((series.makerspace_id,), EventSeries.objects.all(), role="write", strength="update").get(pk=series.pk)
    if locked.status != EventSeries.Status.PUBLISHED:
        raise EventInvalidTransition(gettext("Only a published series can be cancelled."))
    parents = Event.objects.filter(series=locked, status=Event.Status.PUBLISHED, ends_at__gte=timezone.now())
    events = list(lock_domain_parent((locked.makerspace_id,), parents, role="write", strength="update"))
    require_module_locked(locked.makerspace_id, "events")
    for event in events:
        services.cancel(event, actor=actor, notify=False)
    locked.status = EventSeries.Status.CANCELLED
    locked.save(update_fields=("status", "updated_at"))
    calendar_series_changed(locked)
    audit.record(
        actor, "event.series_cancelled", makerspace=locked.makerspace, target=locked,
        meta={"cancelled_count": len(events)},
    )
    notify_series_lifecycle(locked, "series_cancelled")
    return locked, len(events)


@event_write(permission="publish_schedule")
def complete_series(series, *, actor):
    locked = lock_domain_parent((series.makerspace_id,), EventSeries.objects.all(), role="write", strength="update").get(pk=series.pk)
    if locked.status != EventSeries.Status.PUBLISHED:
        raise EventInvalidTransition(gettext("Only a published series can be completed."))
    events = list(lock_domain_parent((locked.makerspace_id,), Event.objects.filter(series=locked), role="write", strength="update"))
    require_module_locked(locked.makerspace_id, "events")
    if not recurrence_exhausted(locked, now=timezone.now()):
        raise EventInvalidTransition(gettext("This series can still create new dates. Set an end first."))
    if any(event.status == Event.Status.PUBLISHED for event in events):
        raise EventInvalidTransition(gettext("Complete or cancel every occurrence first."))
    locked.status = EventSeries.Status.COMPLETED
    locked.save(update_fields=("status", "updated_at"))
    calendar_series_changed(locked)
    audit.record(actor, "event.series_completed", makerspace=locked.makerspace, target=locked)
    notify_series_lifecycle(locked, "series_completed")
    return locked
