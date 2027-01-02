"""Send staff room summaries and source-backed personal notices for event lifecycle changes."""

from contextlib import ExitStack, contextmanager
from functools import wraps
from inspect import signature

from django.db import transaction

from apps.core.lock_order import lock_makerspace_rows
from apps.encryption.events_admission import EventsAdmissionRequired, current_grant, grant_scope, strict_scope
from apps.encryption.preparation import fresh_preparation
from apps.events.models import Event, EventRegistration
from apps.integrations.email_templates import render
from apps.integrations.email_templates_fablab import events_context
from apps.integrations.email_templates_registry_fablab_defaults import (
    EVENTS_REQUESTER_BODIES,
)
from apps.integrations.email_templates_registry_fablab import EVENTS_KEYS
from apps.integrations.fanout_attempt import destination_outcomes
from apps.integrations.fanout_jobs import deferred_fanout, enqueue_job
from apps.integrations.notify import LifecyclePayload, notify_lifecycle
from apps.operations.scheduled_skip_notices import with_reason
from apps.makerspaces.servability import servable_q
from apps.organizations.models import OrganizationMakerspace
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import http_boundary_tenant_write
from apps.tenant_rls.context import capability_context, current, tenant_context

from . import notification_envelopes as envelopes
from .notice_admission import admit_locked_destinations, gate_refusal, organizer_notice, run_admitted
from .runtime_admission import declare_private_scope

# Kept in step with notification_catalog and the email template registry.
EVENT_NOTIFICATION_EVENTS = frozenset(EVENTS_KEYS)


def _admit_lifecycle(target, function):
    # Both the inline commit hook and the outbox sweeper use this worker entry.
    with strict_scope(fresh=True), fresh_preparation():
        return run_admitted(target, function)


def dispatch_event_room(event, destination_id, send):
    """Revalidate an addressed room and bind both sides of its source check."""
    venue_id = event.makerspace_id

    def deliver():
        if destination_id != venue_id and destination_id not in _organizer_tenants(
            event, _organizer_spaces(event.pk, venue_id).filter(makerspace_id=destination_id),
        ):
            return
        with (tenant_context({venue_id, destination_id}, label="events.lifecycle_room"),
              http_boundary_tenant_write(destination_id)):
            grant = current_grant()
            if grant is not None:
                declare_private_scope(grant.events, grant.tenants | {destination_id}, grant.accounts)
            return send()

    with tenant_context(venue_id, label="events.lifecycle_room_venue"):
        return _admit_lifecycle(event, deliver)


def _rooms(event, makerspace, event_name, registration, *, sync):
    source = {"source_kind": envelopes.LIFECYCLE_SOURCE,
              "source_id": f"r{registration.pk}" if registration else f"e{event.pk}",
              "revision": envelopes.lifecycle_revision(event, registration),
              "context": envelopes._context(event, registration, event_name)}
    context = events_context(event, event_name, registration,
                             next_steps=EVENTS_REQUESTER_BODIES.get(event_name, ""))
    staff = render(makerspace, "events", "staff", event_name, context)
    if event_name == "series_generation_failed":
        staff = with_reason(staff, event.series)
    payload = LifecyclePayload(text=staff["text_body"], context=context, source=source,
        data={"event_id": event.pk, "series_id": event.series_id,
              "registration_id": registration.pk if registration else None})

    return notify_lifecycle(makerspace, feature="events", event=event_name, build=lambda: payload,
                            sync=sync, snapshot_on_schedule=True,
                            dispatch_admitted=lambda send: dispatch_event_room(event, makerspace.pk, send))


def _enqueue_inline(function, subject, event_name, *args, **kwargs):
    enqueue_job(subject.makerspace, f"{function.__module__}.{function.__qualname__}",
                (subject, event_name, *args), kwargs, feature="events",
                event=event_name, key=envelopes.new_intent(), inline=True)


def _retry_inline(function):
    parameters = signature(function)

    @wraps(function)
    def wrapped(*args, **kwargs):
        from .services_write_boundary import _held

        try:
            return function(*args, **kwargs)
        except EventsAdmissionRequired:
            raise
        except Exception:
            if _held.get() is None:
                raise  # the job runner records and retries the failed attempt
            # The inner atomic rolled back the fan-out. Keep the event command and
            # persist an independent attempt to run after it commits.
            bound = parameters.bind(*args, **kwargs)
            return _enqueue_inline(function, *bound.args, **bound.kwargs)
    return wrapped


@contextmanager
def _lock_fanout(tenant_ids, function, subject, event_name, *args, owner_pending=(), **kwargs):
    from .services_write_boundary import _held

    held = _held.get()
    if held is not None and not tenant_ids.issubset(set(held[1][0]) & held[3]):
        # A destination without a prior fence and write admission needs its own transaction.
        _enqueue_inline(function, subject, event_name, *args, **kwargs)
        yield set(), set()
        return
    outcomes = destination_outcomes()
    pending = set(tenant_ids)
    completed_rooms = set()
    if outcomes is not None:
        for key, outcome in outcomes.items():
            tenant_id = int(key)
            if outcome["state"] == "complete" or outcome.get("rooms_complete"):
                completed_rooms.add(tenant_id)
            if outcome["state"] == "retired" or (tenant_id in completed_rooms and tenant_id not in owner_pending):
                pending.discard(tenant_id)
            elif tenant_id not in tenant_ids:
                outcomes[key] = {"state": "retired", "reason": "destination_removed"}
    with tenant_context(tenant_ids, label="events.lifecycle_fanout"), ExitStack() as gates:
        refused = {}
        if held is None:
            for tenant_id in sorted(pending):
                try:
                    gates.enter_context(http_boundary_tenant_write(tenant_id))
                except SourceMigrationGateClosed as exc:
                    refused[str(tenant_id)] = gate_refusal(exc)
        pending.difference_update(map(int, refused))
        # If an event command owns this scope, its gates preceded its row locks.
        lock_ids = pending | ({subject.makerspace_id} if outcomes is not None else set())
        locked = set(lock_makerspace_rows(lock_ids, role="lock_only", no_key=True).values_list("pk", flat=True))
        admitted = admit_locked_destinations(locked & pending, pending, refused)
        if refused and outcomes is None:
            # A durable attempt can commit admitted destinations and remember refusals.
            _enqueue_inline(function, subject, event_name, *args, **kwargs)
            yield set(), set()
            return
        if outcomes is not None:
            for key, outcome in refused.items():
                if int(key) in completed_rooms and outcome["state"] == "retry":
                    outcome["rooms_complete"] = True
            outcomes.update(refused)
        yield admitted - completed_rooms, admitted
        if outcomes is not None:
            outcomes.update({str(pk): {"state": "complete"} for pk in admitted})


def _organizer_spaces(event_id, venue_id, *, servable_only=True):
    # is_active on the organization is a KILL SWITCH: it confers no organizer authority, so
    # it must stop this fan-out too -- registration notices carry the registrant's name.
    # Discovery can include migrated destinations so the job records their refusal.
    # The actual room and dispatch queries still require normal servability.
    links = (OrganizationMakerspace.objects.filter(
        organization__organized_events__event_id=event_id,
        organization__is_active=True,
        organization__review_status="approved",
    ).exclude(makerspace_id=venue_id).select_related("makerspace").order_by("makerspace_id").distinct())
    return links.filter(servable_q("makerspace")) if servable_only else links


def _organizer_tenants(event, links):
    ids = links.values_list("makerspace_id", flat=True)
    binding = current()
    if binding is None or not binding.scope:
        return set(ids)
    if not event.organizers.filter(organization__is_active=True, organization__review_status="approved").exists():
        return set()
    # Discover eligible partners even when a registration is bound to its venue.
    with capability_context("notification_fanout", label="events.registration_organizers"):
        return set(ids)


def _snapshot_registration_destination(function):
    @wraps(function)
    def wrapped(event_obj, event_name, registration_id=None, *, sync=False):
        destination_id = None
        if registration_id is not None:
            destination_id = EventRegistration.objects.filter(pk=registration_id, event=event_obj).values_list(
                "registered_via_makerspace_id", flat=True,
            ).first() or event_obj.makerspace_id
        return function(event_obj, event_name, registration_id, sync=sync, registration_destination_id=destination_id)
    return wrapped


@_snapshot_registration_destination
@deferred_fanout(feature="events", admit=_admit_lifecycle)
@_retry_inline
@transaction.atomic
def notify_event_lifecycle(event_obj, event_name, registration_id=None, *, sync=False,
                           registration_destination_id=None):
    event_id, venue = event_obj.pk, event_obj.makerspace
    event = Event.objects.select_related("makerspace", "series").get(pk=event_id)
    registration = (EventRegistration.objects.select_related("member", "registered_via_makerspace")
                    .filter(pk=registration_id, event=event).first() if registration_id is not None else None)
    if registration_id is not None and registration is None:
        return None
    organizers = _organizer_spaces(event_id, venue.pk, servable_only=False) if registration is not None else None
    owner_rows = envelopes.owner_registrations([event], event_name)
    tenant_ids = {venue.pk}
    if organizers is not None:
        tenant_ids.update(_organizer_tenants(event, organizers))
    owner_pending, owner_destination = set(), None
    if registration is not None:
        owner_destination = registration_destination_id or registration.registered_via_makerspace_id or venue.pk
        tenant_ids.add(owner_destination)
    else:
        targets, owner_pending = envelopes.owner_tenants(owner_rows, venue.pk)
        tenant_ids.update(targets)
    with (_lock_fanout(tenant_ids, notify_event_lifecycle, event, event_name, registration_id, sync=sync,
                       registration_destination_id=owner_destination, owner_pending=owner_pending) as (rooms, admitted),
          grant_scope()):
        if not admitted:
            return None
        grant = current_grant()
        if grant is not None and grant.subject[0] == "notice_admission.run_admitted":
            # Destination tenants came from the live registration and organizer links above.
            declare_private_scope(grant.events, grant.tenants | admitted, grant.accounts)
        return _send_event_notices(event, event_name, registration, organizers, owner_rows,
                                   rooms, admitted, owner_destination, sync=sync)


def _send_event_notices(event, event_name, registration, organizers, owner_rows, room_tenants, admitted,
                        owner_destination, *, sync):
    venue = event.makerspace
    intent = envelopes.new_intent()
    venue_result = None
    envelopes.lock_lifecycle_envelopes(room_tenants, event, event_name, registration)
    if venue.pk in room_tenants:
        venue_result = _rooms(event, venue, event_name, registration, sync=sync)
        envelopes.staff_envelopes(venue, event, event_name, registration, intent)
    if registration is not None:
        if owner_destination in admitted and owner_destination == (registration.registered_via_makerspace_id or venue.pk):
            envelopes.owner_envelope(event, event_name, registration, intent)
    else:
        envelopes.owner_fanout(owner_rows, event_name, intent, admitted)
        return venue_result
    delivered_to = {venue.pk}
    for link in organizers.filter(servable_q("makerspace"), makerspace_id__in=room_tenants):
        if link.makerspace_id in delivered_to:
            continue
        delivered_to.add(link.makerspace_id)
        with organizer_notice(event.pk, link.makerspace_id):
            _rooms(event, link.makerspace, event_name, registration, sync=sync)
            envelopes.staff_envelopes(link.makerspace, event, event_name, registration, intent)
    return venue_result


@deferred_fanout(feature="events", admit=_admit_lifecycle)
@_retry_inline
@transaction.atomic
def notify_series_lifecycle(series_obj, event_name, *, sync=False):
    """Send one bounded lifecycle message for a series, never one per occurrence."""
    occurrence = series_obj.occurrences.select_related("makerspace").order_by("starts_at", "pk").first()
    if occurrence is None:
        return None
    occurrences = series_obj.occurrences
    owner_rows = envelopes.owner_registrations(
        occurrences.none() if event_name == "series_generation_failed" else occurrences.all(), event_name,
    )
    targets, owner_pending = envelopes.owner_tenants(owner_rows, series_obj.makerspace_id)
    tenant_ids = {series_obj.makerspace_id, *targets}
    with _lock_fanout(tenant_ids, notify_series_lifecycle, series_obj, event_name,
                      owner_pending=owner_pending, sync=sync) as (rooms, admitted):
        if not admitted:
            return None
        intent = envelopes.new_intent()
        result = None
        envelopes.lock_lifecycle_envelopes(rooms & {series_obj.makerspace_id}, occurrence, event_name, None)
        if series_obj.makerspace_id in rooms:
            result = _rooms(occurrence, series_obj.makerspace, event_name, None, sync=sync)
            envelopes.staff_envelopes(series_obj.makerspace, occurrence, event_name, None, intent)
        if event_name != "series_generation_failed":  # staff-only, never an owner notice
            envelopes.owner_fanout(owner_rows, event_name, intent, admitted)
        return result
