"""Audited mutation boundary for event collaboration invitations."""

from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.lock_order import lock_makerspace_rows
from apps.core.makerspace_admission import tenant_roles
from apps.audit import services as audit
from apps.makerspaces.guards import require_module_locked
from apps.events.services_core import lock_event_parent
from apps.events.models import Event, EventCollaborator
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import is_servable, servable_queryset
from .programme.commands import ProgrammeConflict


def _collaborators(event):
    return list(
        EventCollaborator.objects.filter(event=event)
        .select_related("makerspace")
        .order_by("makerspace__slug", "id")
    )


def validate_partner_slugs(host, slugs, resolved):
    if host.slug in slugs:
        raise ValidationError({"slugs": gettext("The host makerspace cannot collaborate on its own event.")})
    invalid = sorted(slugs - resolved.keys())
    if invalid:
        raise ValidationError({
            "slugs": gettext('Unknown or archived makerspace slug(s): {value}.').format(value=', '.join(invalid)),
        })


def require_seen_partners(spaces, current_ids, expected_slugs):
    """Refuse a full-set replace built from a list that is not the current one (screens-01a F1)."""
    if {space.slug for space in spaces if space.pk in current_ids and is_servable(space)} != set(expected_slugs):
        raise ProgrammeConflict(
            "stale_collaborators",
            gettext("Partner makerspaces changed since you loaded them. Review the list and try again."),
        )


@transaction.atomic
def invite_collaborators(event, *, actor, slugs, expected_slugs=None):
    """Replace an event's invited makerspaces while preserving accepted rows.

    `expected_slugs` (optional) is the set the caller last saw; a different set under the lock
    refuses with 409 so a stale full-set PUT cannot remove a partner added meanwhile. Archived
    partners are left out of the list a caller reads, so they are neither compared nor removed."""
    requested_slugs = set(slugs)
    candidates = dict(servable_queryset(Makerspace.objects.filter(slug__in=requested_slugs))
                      .values_list("slug", "pk"))
    validate_partner_slugs(event.makerspace, requested_slugs, candidates)
    current_ids = set(
        EventCollaborator.objects.filter(event=event).values_list(
            "makerspace_id", flat=True
        )
    )
    candidate_ids = set(candidates.values())
    ids = {event.makerspace_id, *current_ids, *candidate_ids}
    writes = {event.makerspace_id, *(current_ids ^ candidate_ids)}
    locked_spaces = list(lock_makerspace_rows(
        ids, role=tenant_roles(ids, write_tenants=writes, pii_tenants=()),
        archived_cleanup=current_ids - candidate_ids,
    ))
    locked_event = lock_event_parent(event, strength="update").first()
    if locked_event is None or set(EventCollaborator.objects.filter(event=event).values_list(
        "makerspace_id", flat=True,
    )) != current_ids:
        raise ProgrammeConflict("scope_changed", gettext("Event participants changed. Retry the command."))
    if expected_slugs is not None:
        require_seen_partners(locked_spaces, current_ids, expected_slugs)
    host = next(row for row in locked_spaces if row.pk == locked_event.makerspace_id)
    # The view's `_manageable_event` module check is unlocked. Re-check it now that the
    # host row is held, so a concurrent uninstall cannot slip in and leave collaborator
    # rows created for a module that is off -- the same creation-boundary rule
    # `register()` and `publish()` follow.
    require_module_locked(host.pk, "events")
    resolved = {
        row.slug: row
        for row in locked_spaces
        if row.slug in requested_slugs and row.pk != locked_event.makerspace_id and is_servable(row)
    }
    validate_partner_slugs(host, requested_slugs, resolved)
    if {slug: row.pk for slug, row in resolved.items()} != candidates:
        raise ProgrammeConflict("scope_changed", gettext("Event participants changed. Retry the command."))

    requested_ids = {row.pk for row in resolved.values()}
    dropped = EventCollaborator.objects.filter(event=locked_event).exclude(makerspace_id__in=requested_ids)
    if expected_slugs is not None:
        dropped = dropped.filter(makerspace__slug__in=expected_slugs)
    dropped.delete()
    existing = {
        row.makerspace_id: row
        for row in EventCollaborator.objects.filter(
            event=locked_event,
            makerspace_id__in=requested_ids,
        )
    }
    for makerspace in resolved.values():
        row = existing.get(makerspace.pk)
        if row is None:
            EventCollaborator.objects.create(
                event=locked_event,
                makerspace=makerspace,
                invited_by=actor,
            )
        # A row that is still listed keeps whatever answer it already gave -- accepted AND
        # declined alike. Resetting a declined row to INVITED here looked like "re-invite",
        # but the payload is the whole set: adding one new partner would silently reopen
        # every previously declined invitation and erase who declined and when. Re-inviting
        # someone who said no is a deliberate act, so it goes through remove-then-add.

    resulting_slugs = sorted(resolved)
    audit.record(
        actor,
        "event.collaborators_changed",
        makerspace=host,
        target=locked_event,
        meta={"slugs": resulting_slugs},
    )
    return _collaborators(locked_event)


@transaction.atomic
def remove_collaborator(collaborator_id, *, actor):
    """Delete ONE collaboration row and audit it.

    Deliberately not "rebuild the invited set without this one" via
    `invite_collaborators`: that path validates every remaining slug and rejects archived
    ones, so removing collaborator A would 400 merely because unrelated collaborator B had
    since been archived -- the advertised removal would fail for a reason the operator
    cannot see or act on.
    """
    # Read the event id WITHOUT a row lock first. Locking the collaboration together with
    # its joined event (a `select_for_update().select_related(...)` locks both) would take
    # them in the opposite order to `invite_collaborators`, and a concurrent replace holding
    # the event while waiting on this row deadlocks against this row waiting on the event.
    source = (
        EventCollaborator.objects.filter(pk=collaborator_id)
        .values_list("event_id", "event__makerspace_id", "makerspace_id")
        .first()
    )
    if source is None:
        raise NotFound(gettext("This collaboration no longer exists."))
    event_id, host_id, partner_id = source
    list(lock_makerspace_rows((host_id, partner_id), role="write", archived_cleanup=(partner_id,)))
    seed = Event.objects.only("makerspace_id", "series_id").filter(pk=event_id, makerspace_id=host_id).first()
    locked_event = lock_event_parent(seed, strength="update").first() if seed is not None else None
    locked_row = (
        EventCollaborator.objects.select_for_update(of=("self",))
        .select_related("makerspace")
        .filter(pk=collaborator_id, event=locked_event, makerspace_id=partner_id)
        .first()
    )
    if locked_row is None:
        raise NotFound(gettext("This collaboration no longer exists."))
    require_module_locked(locked_event.makerspace_id, "events")
    slug = locked_row.makerspace.slug
    locked_row.delete()
    remaining = sorted(
        EventCollaborator.objects.filter(event=locked_event).values_list(
            "makerspace__slug", flat=True
        )
    )
    audit.record(
        actor,
        "event.collaborators_changed",
        makerspace=locked_event.makerspace,
        target=locked_event,
        meta={"removed": slug, "collaborators": remaining},
    )
    return locked_event


def require_answerable(status, accept):
    """r2 F9: accept and decline answer an open invitation; `accept: false` on an accepted row is leaving.

    Anything else (re-accepting after declining or leaving, answering twice) is a 409: the host invites again
    to restart. Shared by the series answer (`services_series_collaboration.respond`).
    """
    allowed = {EventCollaborator.Status.INVITED} | (set() if accept else {EventCollaborator.Status.ACCEPTED})
    if status not in allowed:
        raise ProgrammeConflict("collaboration_already_answered", gettext(
            "This invitation was already answered. Ask the host to invite your makerspace again."))


@transaction.atomic
def respond_to_invitation(collaborator, *, actor, accept: bool):
    from . import event_authority
    from .services_preflight import fresh_actor
    from apps.makerspaces.platform import module_enabled

    host_id = collaborator.event.makerspace_id
    spaces = {row.pk: row for row in lock_makerspace_rows((host_id, collaborator.makerspace_id), role="write")}
    makerspace = spaces.get(collaborator.makerspace_id)
    seed = Event.objects.only("makerspace_id", "series_id").filter(pk=collaborator.event_id, makerspace_id=host_id).first()
    event = lock_event_parent(seed, strength="update", role="lock_only").first() if seed is not None else None
    if makerspace is None or event is None or host_id not in spaces or not module_enabled(spaces[host_id], "events"):
        raise NotFound()
    try:
        locked = EventCollaborator.objects.select_for_update().get(
            pk=collaborator.pk,
            event=event,
            makerspace_id=makerspace.pk,
        )
    except EventCollaborator.DoesNotExist:
        # The host can remove the invitation between the view's lookup and this lock.
        # Without this the raced delete surfaces as an untyped 500 rather than the
        # documented 404.
        raise NotFound(gettext("This collaboration invitation no longer exists.")) from None
    # The collaborator's own module gate, re-checked under its now-locked row.
    makerspace = require_module_locked(makerspace.pk, "events")
    actor = fresh_actor(actor)
    event_authority.require_tenant(actor, makerspace)
    require_answerable(locked.status, accept)
    locked.makerspace = makerspace
    # Declining an ACCEPTED row is the partner leaving (F13): audited as such, and the
    # caller tells the host which of the three answers it was.
    locked.previous_status = locked.status
    locked.status = (
        EventCollaborator.Status.ACCEPTED
        if accept
        else EventCollaborator.Status.DECLINED
    )
    locked.responded_by = actor
    locked.responded_at = timezone.now()
    locked.save(update_fields=("status", "responded_by", "responded_at"))
    action = (
        "event.collaboration_accepted"
        if accept
        else "event.collaboration_left"
        if locked.previous_status == EventCollaborator.Status.ACCEPTED
        else "event.collaboration_declined"
    )
    audit.record(
        actor,
        action,
        makerspace=makerspace,
        target=locked,
        meta={"event_id": locked.event_id},
    )
    return locked
