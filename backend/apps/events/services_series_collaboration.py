from contextlib import contextmanager

from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.core.lock_order import lock_domain_parent, makerspace_write_boundary
from apps.core.makerspace_admission import tenant_roles
from apps.events import event_authority
from apps.events.models import Event, EventCollaborator, EventSeries, EventSeriesCollaborator
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.makerspaces.resource_grant_locks import lock_tenant_authority
from apps.makerspaces.servability import servable_queryset

from .programme.commands import ProgrammeConflict
from .staff_grant_locks import lock_authority


def accepted_series_tenant_ids(series_id):
    return set(EventSeriesCollaborator.objects.filter(
        series_id=series_id, status=EventSeriesCollaborator.Status.ACCEPTED,
    ).values_list("makerspace_id", flat=True))


def materialization_writes(series, partners, *, now):
    from copy import copy
    from .services_series_templates import pending_occurrences
    if partners and now is not None and series.status in {EventSeries.Status.DRAFT, EventSeries.Status.PUBLISHED}:
        return partners if pending_occurrences(copy(series), now=now) else set()
    return set()


@contextmanager
def lock_series_for_materialization(series_id, host_id, *, now):
    from .services_write_boundary import SCOPE_RETRIES

    parents = EventSeries.objects.filter(pk=series_id, makerspace_id=host_id)
    for _ in range(SCOPE_RETRIES):
        partners = accepted_series_tenant_ids(series_id)
        lock_tenants = {host_id, *partners}
        projected = materialization_writes(parents.get(), partners, now=now) if partners and now is not None else set()
        write_tenants = {host_id, *projected}
        roles = tenant_roles(lock_tenants, write_tenants=write_tenants, pii_tenants=(host_id,))
        with makerspace_write_boundary(lock_tenants, role=roles, pii_tenants=(host_id,), no_key=False):
            series = lock_domain_parent((host_id,), parents, role="lock_only", strength="update", pii_tenants=()).get()
            if (accepted_series_tenant_ids(series_id) == partners
                    and materialization_writes(series, partners, now=now) == projected):
                yield series
                return
            # Release this attempt's locks before discovering an expanded tenant set.
            transaction.set_rollback(True)
    raise ProgrammeConflict("scope_changed", gettext("Event participants changed. Retry the command."))


def _rows(series):
    return series.collaborators.select_related("makerspace").order_by("makerspace__slug", "pk")


def _require_events(spaces, space_ids):
    expected = set(space_ids)
    if not expected <= spaces.keys():
        raise NotFound(gettext("A series makerspace no longer exists."))
    for space_id in sorted(expected):
        require_module(spaces[space_id], "events")


def _project(source):
    if source.status != EventSeriesCollaborator.Status.ACCEPTED:
        return
    for event in Event.objects.filter(
        series=source.series,
        ends_at__gte=timezone.now(),
    ).order_by("pk"):
        EventCollaborator.objects.update_or_create(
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


def invite_collaborators(series, *, actor, slugs, expected_slugs=None):
    """Replace the partner set. `expected_slugs` works as on a single event (screens-01a F1)."""
    normalized = sorted({str(slug).strip().lower() for slug in slugs if str(slug).strip()})
    spaces = list(servable_queryset(
        Makerspace.objects.filter(slug__in=normalized), relation=None
    ).order_by("pk"))
    by_slug = {space.slug: space for space in spaces}
    invalid = sorted(set(normalized) - set(by_slug))
    if series.makerspace.slug in normalized:
        invalid.append(series.makerspace.slug)
    if invalid:
        raise serializers.ValidationError({"slugs": gettext('Unknown or host slug(s): {value}.').format(value=', '.join(invalid))})
    requested_ids = {space.pk for space in spaces}
    current_ids = set(series.collaborators.values_list("makerspace_id", flat=True))
    host_id = series.makerspace_id
    lock_tenants = {host_id, *requested_ids, *current_ids}
    write_tenants = {host_id, *(requested_ids ^ current_ids)}
    roles = tenant_roles(lock_tenants, write_tenants=write_tenants, pii_tenants=())
    with makerspace_write_boundary(lock_tenants, role=roles, no_key=False,
                                  archived_cleanup=current_ids - requested_ids) as locked_spaces:
        _require_events(locked_spaces, {host_id, *requested_ids})
        locked = lock_domain_parent((host_id,), EventSeries.objects.all(), role="lock_only", strength="update", pii_tenants=()).get(pk=series.pk)
        actor = lock_authority(actor, locked)
        event_authority.require(actor, locked, None)
        existing = {row.makerspace_id: row for row in locked.collaborators.all()}
        if existing.keys() != current_ids:
            raise ProgrammeConflict("scope_changed", gettext("Event participants changed. Retry the command."))
        removable = current_ids - requested_ids
        if expected_slugs is not None:
            from .collaborator_services import require_seen_partners
            require_seen_partners(locked_spaces.values(), current_ids, expected_slugs)
            removable = {pk for pk in removable if locked_spaces[pk].slug in expected_slugs}
        removed = [existing[pk].pk for pk in removable]
        if removed:
            EventCollaborator.objects.filter(source_series_collaboration_id__in=removed).delete()
            EventSeriesCollaborator.objects.filter(pk__in=removed).delete()
        for partner_id in sorted(requested_ids - current_ids):
            EventSeriesCollaborator.objects.create(series=locked, makerspace_id=partner_id, invited_by=actor)
        audit.record(
            actor, "event.series_collaborators_changed", makerspace=locked.makerspace,
            target=locked, meta={"slugs": normalized},
        )
        return _rows(locked)


def remove_collaborator(collaborator_id, *, actor):
    source = EventSeriesCollaborator.objects.filter(pk=collaborator_id).values_list(
        "series_id", "series__makerspace_id", "makerspace_id"
    ).first()
    if source is None:
        raise NotFound(gettext("This series collaboration no longer exists."))
    series_id, host_id, partner_id = source
    tenant_ids = (host_id, partner_id)
    with makerspace_write_boundary(tenant_ids, role="write", no_key=False, archived_cleanup=(partner_id,)) as spaces:
        _require_events(spaces, tenant_ids)
        series = lock_domain_parent((host_id,), EventSeries.objects.filter(pk=series_id), role="lock_only", strength="update", pii_tenants=()).first()
        row = EventSeriesCollaborator.objects.select_for_update().filter(
            pk=collaborator_id, series=series, makerspace_id=partner_id
        ).first()
        if row is None:
            raise NotFound(gettext("This series collaboration no longer exists."))
        actor = lock_authority(actor, series)
        event_authority.require(actor, series, None)
        EventCollaborator.objects.filter(source_series_collaboration=row).delete()
        row.delete()
        audit.record(
            actor, "event.series_collaborators_changed", makerspace=series.makerspace,
            target=series, meta={"removed": spaces[partner_id].slug},
        )


def respond(collaborator, *, actor, accept):
    host_id = collaborator.series.makerspace_id
    tenant_ids = (host_id, collaborator.makerspace_id)
    with makerspace_write_boundary(tenant_ids, role="write", no_key=False) as spaces:
        _require_events(spaces, tenant_ids)
        series = lock_domain_parent(
            (host_id,), EventSeries.objects.filter(pk=collaborator.series_id), role="lock_only", strength="update", pii_tenants=(),
        ).first()
        space = spaces[collaborator.makerspace_id]
        row = EventSeriesCollaborator.objects.select_for_update().filter(
            pk=collaborator.pk, series=series, makerspace_id=space.pk
        ).first()
        if row is None:
            raise NotFound(gettext("This series collaboration invitation no longer exists."))
        actor = lock_tenant_authority(actor, row)
        if not event_authority._active(actor):
            from apps.admin_api.permissions import deny_local
            deny_local(actor, space.pk)
        event_authority.require_tenant(actor, space)
        from .collaborator_services import require_answerable
        require_answerable(row.status, accept)  # r2 F9: only an open invitation is answered; leaving is the rest
        # r2 F7: declining an ACCEPTED series row is the partner leaving; the caller tells the host which.
        row.previous_status = row.status
        left = not accept and row.previous_status == EventSeriesCollaborator.Status.ACCEPTED
        row.status = (
            EventSeriesCollaborator.Status.ACCEPTED
            if accept else EventSeriesCollaborator.Status.DECLINED
        )
        row.responded_by = actor
        row.responded_at = timezone.now()
        row.save(update_fields=("status", "responded_by", "responded_at"))
        if accept:
            _project(row)
        else:
            EventCollaborator.objects.filter(source_series_collaboration=row).delete()
        audit.record(
            actor,
            "event.series_collaboration_accepted" if accept
            else "event.series_collaboration_left" if left else "event.series_collaboration_declined",  # r3 F4
            makerspace=space, target=row, meta={"series_id": series.pk, "left": left},
        )
        return row
