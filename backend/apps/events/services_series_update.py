"""Series edits and projection onto locked future occurrences."""

from django.utils.translation import gettext
from django.utils import timezone
from django.db import transaction
from django.db.models import Count, Q
from rest_framework import serializers
from apps.audit import services as audit
from apps.makerspaces.guards import require_module_locked
from . import services
from .exceptions import EventInvalidTransition
from apps.core.lock_order import lock_domain_parent
from .models import Event, EventSeries
from .services_recurrence import normalize_rule
from .services_series_collaboration import accepted_series_tenant_ids, materialization_writes
from .services_write_boundary import event_write, require_declared_writes
from .services_calendar import CALENDAR_SERIES_FIELDS, calendar_series_changed
from .services_series_templates import (
    _written_form,SERIES_FIELDS, RECURRENCE_FIELDS, _validate,
                              _apply_template, _materialize_locked, pending_occurrences)

def _rule_parts(value):
    normalized = normalize_rule(value)
    parts = [part.split("=", 1) for part in normalized.split(";")]
    if len({name for name, _ in parts}) != len(parts):
        return normalized
    values = {"INTERVAL": ("1",)}
    values.update((name, tuple(sorted(value.split(",")))) for name, value in parts)
    return values


def _prepare_edit(locked, actor, effective_from, changes):
    if locked.status not in (EventSeries.Status.DRAFT, EventSeries.Status.PUBLISHED):
        raise EventInvalidTransition("Terminal series cannot be updated.")
    unknown = set(changes) - SERIES_FIELDS
    if unknown:
        raise serializers.ValidationError({field: "This field cannot be updated." for field in unknown})
    from .event_authority import require
    if set(changes) & RECURRENCE_FIELDS:
        require(actor, locked, "publish_schedule")
    if set(changes) - RECURRENCE_FIELDS or not changes:
        require(actor, locked, "edit_details")
    if "payment_amount" in changes:
        require(actor, locked, None)
    changes = dict(changes)
    for field in RECURRENCE_FIELDS & changes.keys():
        before, after = getattr(locked, field), changes[field]
        if field == "recurrence_rule":
            before, after = _rule_parts(before), _rule_parts(after)
        if before == after:
            del changes[field]
    recurrence_changed = bool(RECURRENCE_FIELDS & changes.keys())
    if recurrence_changed and locked.status == EventSeries.Status.PUBLISHED and effective_from is None:
        raise serializers.ValidationError({"effective_from": gettext("Required for a published schedule change.")})
    return changes, recurrence_changed


def _future_occurrences(series, cutoff):
    return Event.objects.filter(
        series=series, starts_at__gte=cutoff,
        status__in=(Event.Status.DRAFT, Event.Status.PUBLISHED),
    )


@transaction.atomic
def preview_series(series, *, actor, effective_from=None, **changes):
    locked = lock_domain_parent((series.makerspace_id,), EventSeries.objects.all(), role="lock_only", strength="key_share").get(pk=series.pk)
    changes, recurrence_changed = _prepare_edit(locked, actor, effective_from, changes)
    if not recurrence_changed:
        return {"added_dates": [], "cancelled_dates": [], "live_registration_count": 0}
    from .notification_envelopes import OWNER_FANOUT_STATUSES
    now = timezone.now()
    future = _future_occurrences(locked, effective_from or now)
    cancelled = list(future.order_by("starts_at", "pk").values_list("starts_at", flat=True))
    live_count = future.filter(status=Event.Status.PUBLISHED).aggregate(
        count=Count("registrations", filter=Q(registrations__status__in=OWNER_FANOUT_STATUSES["cancelled"])),
    )["count"]
    for field, value in changes.items():
        setattr(locked, field, value)
    locked.revision += 1
    _validate(locked)
    return {
        "added_dates": [item.starts_at for item in pending_occurrences(locked, now=now)],
        "cancelled_dates": cancelled,
        "live_registration_count": live_count,
    }


def _keep_draft_occurrence(event):
    # Preserve immutable designs, private artwork and protected references.
    from .models_booking_decision import EventBookingDecision
    website = getattr(event, "website_page", None)
    return (EventBookingDecision.objects.filter(event_id=event.pk).exists()
            or event.machine_booking_links.exists()
            or event.certificate_template_revisions.exists() or event.certificate_artworks.exists()
            or event.hackathon_applications.exists() or event.eventroleassignment_set.exists()
            or event.registrations.exists() or bool(website and website.revisions.exists()))


def _edit_writes(series, values):
    changes, recurrence_changed = _prepare_edit(
        series, values["actor"], values.get("effective_from"), values.get("changes", {}),
    )
    if not changes:
        return set()
    for field, value in changes.items():
        setattr(series, field, value)
    _validate(series)
    now = timezone.now()
    partners = accepted_series_tenant_ids(series.pk)
    writes = set()
    if recurrence_changed:
        drafts = _future_occurrences(series, values.get("effective_from") or now).filter(status=Event.Status.DRAFT)
        for event in drafts.filter(collaborators__isnull=False).distinct():
            if not _keep_draft_occurrence(event):
                writes.update(event.collaborators.values_list("makerspace_id", flat=True))
        series.revision += 1
    return writes | materialization_writes(series, partners, now=now)


@event_write(extra_writes=_edit_writes)
def update_series(series, *, actor, effective_from=None, **changes):
    locked = lock_domain_parent((series.makerspace_id,), EventSeries.objects.all(), role="lock_only", strength="update").get(pk=series.pk)
    changes, recurrence_changed = _prepare_edit(locked, actor, effective_from, changes)
    if not changes:
        return locked, [], []
    now = timezone.now()
    cutoff = effective_from or now
    old_revision = locked.revision
    old_audience = locked.registration_audience
    if "registration_audience" in changes:
        from .registration_access import refuse_members_audience
        refuse_members_audience(locked.makerspace, changes["registration_audience"], old_audience)  # decision 2150
        from . import event_authority
        from .event_permissions import EDIT_DETAILS
        # Tenant and programme locks precede authority rows.
        occurrences = list(lock_domain_parent((locked.makerspace_id,), locked.occurrences.all(), role="lock_only", strength="update"))
        from .services_series_admission import lock_series_admission_sources
        lock_series_admission_sources(locked, occurrences, changes["registration_audience"], actor)
        require_module_locked(locked.makerspace_id, "events")
        from .staff_grant_locks import lock_authority
        actor = lock_authority(actor, locked)
        event_authority.require(actor, locked, EDIT_DETAILS)
        locked.organization_admission_blocked = False
    if "custom_form" in changes:
        changes["custom_form"] = _written_form(changes["custom_form"], stored=locked.custom_form)
    for field, value in changes.items():
        setattr(locked, field, value)
    if recurrence_changed:
        locked.revision += 1
    _validate(locked)
    locked.save(update_fields=(*sorted(changes), "revision", "organization_admission_blocked", "updated_at"))
    from .website_revisions import refresh_owner_anchor
    refresh_owner_anchor(locked, actor)
    if set(changes) & CALENDAR_SERIES_FIELDS:
        calendar_series_changed(locked)

    future = list(lock_domain_parent((locked.makerspace_id,), _future_occurrences(locked, cutoff), role="lock_only", strength="update"))
    require_module_locked(locked.makerspace_id, "events")
    removed = []
    if recurrence_changed:
        from .notification_envelopes import OWNER_FANOUT_STATUSES
        for event in future:
            if event.status == Event.Status.PUBLISHED:
                has_live_registrations = event.registrations.filter(
                    status__in=OWNER_FANOUT_STATUSES["cancelled"],
                ).exists()
                services.cancel(event, actor=actor, notify=has_live_registrations)
            elif _keep_draft_occurrence(event):
                event.status = Event.Status.CANCELLED
                event.version += 1
                # Cancelled occurrences have public calendars. A retained draft
                # has never been published, so retirement must also keep it private.
                event.is_public = False
                event.save(update_fields=("status", "is_public", "version", "updated_at"))
                from .programme_locks import current_locks
                from .hackathons.admission_lifecycle import cancel_event_locked
                from .contributions.admission_adapter import cancel_event_locked as cancel_roles
                locks = current_locks(event.pk)
                cancel_event_locked(event_id=event.pk, actor=actor, locks=locks)
                cancel_roles(event=event, actor=actor, locks=locks)
                services._audit(event, actor, "event.cancelled", event,
                                {"old_status": Event.Status.DRAFT, "new_status": Event.Status.CANCELLED})
            else:
                require_declared_writes(event.collaborators.values_list("makerspace_id", flat=True))
                event_id = event.pk
                from .services_website_assets import schedule_occurrence_asset_cleanup
                schedule_occurrence_asset_cleanup(event)
                event.delete()
                removed.append(event_id)
                audit.record(
                    actor, "event.series_occurrence_removed", makerspace=locked.makerspace,
                    target=locked, meta={"event_id": event_id, "old_revision": old_revision},
                )
    else:
        for event in future:
            _apply_template(locked, event, set(changes), actor=actor)
    # Details edits also fill previously unmaterialized dates and enforce the same budgets.
    created = _materialize_locked(locked, actor=actor, now=now)
    audit.record(
        actor, "event.series_updated", makerspace=locked.makerspace, target=locked,
        meta={
            "changed_fields": sorted(changes), "old_revision": old_revision,
            "new_revision": locked.revision, "removed_ids": removed,
            "created_ids": [event.pk for event in created],
        },
    )
    if "registration_audience" in changes:
        from .organization_audience import candidate_ids
        audit.record(actor, "event.series_audience_updated", makerspace=locked.makerspace, target=locked,
                     meta={"old_audience": old_audience, "new_audience": locked.registration_audience,
                           "organization_ids": sorted(candidate_ids(locked))})
    return locked, created, removed
