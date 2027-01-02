from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework import serializers

from apps.audit import services as audit
from apps.events.exceptions import EventInvalidTransition
from apps.core.lock_order import lock_makerspace
from apps.events.models import (
    Event,
    EventCollaborator,
    EventOrganizer,
    EventSeries,
)
from apps.events.services_recurrence import (
    occurrences,
    validate_series_recurrence,
)
from apps.events.services_series_collaboration import lock_series_for_materialization
from apps.events.services_calendar import (
    CALENDAR_SERIES_FIELDS,
    calendar_event_changed,
    calendar_series_changed,
)
from apps.forms_schema.collectable import saved_form
from apps.forms_schema.validation import validate_form_schema
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module, require_module_locked


TEMPLATE_FIELDS = frozenset({
    "title", "description", "location", "location_kind", "venue_address", "venue_map_url", "custom_form", "capacity",
    "payment_amount", "registration_requires_approval", "registration_audience",
    "registration_cutoff_lead_minutes", "cancellation_cutoff_hours", "is_public",
})
RECURRENCE_FIELDS = frozenset({
    "recurrence_timezone", "dtstart_local_date", "dtstart_local_time",
    "recurrence_rule", "duration_minutes",
})
# `listing` is copied to occurrences at generation only; each occurrence then owns its own.
SERIES_FIELDS = TEMPLATE_FIELDS | RECURRENCE_FIELDS | {"listing"}


def occurrence_inherited_value(event, field):
    series = event.series
    if field == "starts_at":
        local_text = event.series_occurrence_key.split(":", 1)[1]
        local = datetime.strptime(local_text, "%Y%m%dT%H%M%S").replace(
            tzinfo=ZoneInfo(series.recurrence_timezone), fold=0
        )
        return local.astimezone(dt_timezone.utc)
    if field == "ends_at":
        start = occurrence_inherited_value(event, "starts_at")
        return start + timedelta(minutes=series.duration_minutes)
    if field == "registration_cutoff_at":
        return None
    if field == "timezone_name":
        return series.recurrence_timezone
    if field == "image_key":
        return ""
    return getattr(series, field)


def _written_form(schema, *, stored=None):
    """Only a form being written is checked; an earlier one stays editable and is offered without its age question."""
    try:
        return saved_form(schema, stored=stored)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({"custom_form": exc.messages}) from exc


def _validate(series):
    from .registration_access import validate_event_audience
    # Model.clean() can project website windows using this duration, even when
    # full_clean() has already found a field error.
    try:
        series._meta.get_field("duration_minutes").clean(series.duration_minutes, series)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({"duration_minutes": exc.messages}) from exc
    validate_event_audience(series)
    if "custom_form" in series.__dict__:
        try:
            series.custom_form = validate_form_schema(series.custom_form)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"custom_form": exc.messages}) from exc
    series.recurrence_rule = validate_series_recurrence(series)
    try:
        series.full_clean(validate_unique=False, validate_constraints=False)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise serializers.ValidationError(detail) from exc


def _event_values(series, occurrence):
    return {
        "makerspace": series.makerspace,
        "series": series,
        "series_occurrence_key": occurrence.key,
        "series_revision": series.revision,
        "title": series.title,
        "description": series.description,
        "starts_at": occurrence.starts_at,
        "ends_at": occurrence.ends_at,
        "location": series.location,
        "location_kind": series.location_kind,
        "venue_address": series.venue_address,
        "venue_map_url": series.venue_map_url,
        "custom_form": series.custom_form,
        "capacity": series.capacity,
        "payment_amount": series.payment_amount,
        "registration_requires_approval": series.registration_requires_approval,
        "registration_audience": series.registration_audience,
        "organization_admission_blocked": series.organization_admission_blocked,
        "cancellation_cutoff_hours": series.cancellation_cutoff_hours,
        "registration_cutoff_lead_minutes": series.registration_cutoff_lead_minutes,
        "is_public": series.is_public,
        "listing": series.listing,
        "status": (
            Event.Status.PUBLISHED
            if series.status == EventSeries.Status.PUBLISHED
            else Event.Status.DRAFT
        ),
        "timezone_name": series.recurrence_timezone,
        "created_by": series.created_by,
    }


def _project_authority(series, event):
    from .services_write_boundary import require_declared_writes
    sources = list(series.collaborators.filter(status="accepted"))
    require_declared_writes(source.makerspace_id for source in sources)
    for source in sources:
        EventCollaborator.objects.get_or_create(
            event=event,
            makerspace=source.makerspace,
            defaults={
                "status": EventCollaborator.Status.ACCEPTED,
                "invited_by": source.invited_by,
                "responded_by": source.responded_by,
                "responded_at": source.responded_at,
                "source_series_collaboration": source,
            },
        )
    from apps.events.services_series_organizers import project_organizer

    for source in series.organizers.all():
        project_organizer(source, [event])


def pending_occurrences(series, *, now):
    generated = occurrences(series, now=now)
    existing = set(
        Event.objects.filter(series=series).values_list("series_occurrence_key", flat=True)
    )
    return [item for item in generated if item.key not in existing]


def _materialize_locked(series, *, actor, now):
    from .registration_access import validate_event_audience
    validate_event_audience(series)
    pending = pending_occurrences(series, now=now)
    if series.status == EventSeries.Status.PUBLISHED and pending:
        limits.check_quota(series.makerspace, "events", adding=len(pending))
    elif pending:
        # Draft occurrences consume the monthly creation allowance even though
        # they do not yet consume the live/published events allowance.
        from apps.managed_hosting.space_quotas import check_space_quota
        check_space_quota(series.makerspace, "events_monthly", adding=len(pending))
    created = []
    for item in pending:
        event = Event.objects.create(**_event_values(series, item))
        _project_authority(series, event)
        from .ticketing import copy_series_tickets
        copy_series_tickets(series, event, actor=actor)
        audit.record(
            actor, "event.series_occurrence_created", makerspace=series.makerspace,
            target=event, meta={"series_id": series.pk, "occurrence_key": item.key},
        )
        created.append(event)
    series.last_materialized_at = now
    series.last_generation_error_code = ""
    series.save(update_fields=(
        "recurrence_rule", "last_materialized_at", "last_generation_error_code", "updated_at"
    ))
    return created


@transaction.atomic
def create_series(*, makerspace, actor, **values):
    locked_space = lock_makerspace(makerspace.pk, role="write")
    require_module_locked(locked_space, "events")
    from .registration_access import effective_default_audience, refuse_members_audience
    refuse_members_audience(locked_space, values.get("registration_audience"))  # decision 2150: an explicit choice only
    values.setdefault("registration_audience", effective_default_audience(locked_space))
    templates = values.pop("ticket_types", [])
    unknown = set(values) - SERIES_FIELDS
    if unknown:
        raise serializers.ValidationError({field: "Unknown field." for field in unknown})
    series = EventSeries(makerspace=locked_space, created_by=actor, **values)
    _validate(series)
    _written_form(series.custom_form)
    series.save()
    from .ticketing import create_series_ticket_templates
    create_series_ticket_templates(series, templates, actor)
    created = _materialize_locked(series, actor=actor, now=timezone.now())
    audit.record(
        actor, "event.series_created", makerspace=locked_space, target=series,
        meta={"occurrence_ids": [event.pk for event in created]},
    )
    return series, created


def extend_series(series, *, actor=None):
    now = timezone.now()
    with lock_series_for_materialization(series.pk, series.makerspace_id, now=now) as locked:
        if locked.status in (EventSeries.Status.CANCELLED, EventSeries.Status.COMPLETED):
            raise EventInvalidTransition("Terminal series cannot be extended.")
        locked.makerspace = require_module(locked.makerspace_id, "events")
        created = _materialize_locked(locked, actor=actor, now=now)
        audit.record(
            actor, "event.series_extended", makerspace=locked.makerspace, target=locked,
            meta={"created_ids": [event.pk for event in created]},
        )
    return locked, created


def _require_room(event, capacity):
    """FLOW-EVENTS: a series template must not shrink an occurrence below its registrations or held seats."""
    from .capacity import confirmed_occupancy, held_seats
    from .exceptions import CapacityConflict
    taken = confirmed_occupancy(event) + held_seats(event)
    if taken > capacity:
        raise CapacityConflict("Capacity cannot be below confirmed occupancy and seats held by orders.")


def _apply_template(series, event, changed_fields, *, actor=None):
    old_audience = event.registration_audience
    was_blocked = event.organization_admission_blocked
    overrides = set(event.series_override_fields or [])
    applied = []
    if "capacity" in changed_fields and "capacity" not in overrides and series.capacity > 0:
        _require_room(event, series.capacity)
    for field in changed_fields & TEMPLATE_FIELDS:
        if (field == "registration_requires_approval" and event.status != event.Status.DRAFT
                and getattr(series, field) != event.registration_requires_approval):
            continue  # FLOW-EVENTS (1135): `update_event` refuses this on a live event, so the template skips it too
        if field not in overrides:
            setattr(event, field, getattr(series, field))
            applied.append(field)
    if "registration_audience" in applied:
        event.organization_admission_blocked = series.organization_admission_blocked
        applied.append("organization_admission_blocked")
    if applied:
        event.version += 1
        applied.append("version")
        event.save(update_fields=(*sorted(applied), "updated_at"))
        if was_blocked and not event.organization_admission_blocked:
            from .services_core import _may_promote
            from .services_registration_state import promote_automatically
            if _may_promote(event, timezone.now()):
                # The caller holds the occurrence and audience-source locks until commit.
                promote_automatically(event, actor)
        if "capacity" in applied and not was_blocked:
            # FLOW-EVENTS: a capacity raise through the template fills the waitlist, as `update_event` does.
            from .capacity import confirmed_occupancy
            from .hackathons.admission_bridge import requires_admission
            from .services_core import _may_promote
            from .services_registration_state import promote_automatically
            confirmed = confirmed_occupancy(event)
            if _may_promote(event, timezone.now()) and (not event.capacity or event.capacity > confirmed) and (
                    requires_admission(event.pk) or not event.registration_requires_approval):
                promote_automatically(event, actor, None if event.capacity == 0 else event.capacity - confirmed)
        if "payment_amount" in applied:
            from apps.payments.price_drop.triggers import after_event_price  # 1135: same refund hook as a single edit
            after_event_price(actor, event)
        if "registration_audience" in applied:
            from .organization_audience import candidate_ids
            audit.record(actor, "event.audience_updated", makerspace=event.makerspace, target=event,
                         meta={"old_audience": old_audience, "new_audience": event.registration_audience,
                               "organization_ids": sorted(candidate_ids(event))})
        if set(applied) & {"title", "description", "location", "is_public"}:
            calendar_event_changed(event)

