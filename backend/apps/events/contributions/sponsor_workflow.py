"""Manage event sponsors and track links under the programme write boundary."""

from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext

from apps.audit.services import record
from apps.events.judging.models_definitions import HackathonTrack
from apps.events.programme.commands import execute_command

from . import commands
from .errors import ProgrammeError
from .models_roles import EventSponsor, EventSponsorTrack


def sponsors_for(event):
    return EventSponsor.objects.filter(event=event, makerspace_id=event.makerspace_id)


def tracks_for(sponsor):
    return EventSponsorTrack.objects.filter(sponsor=sponsor, event_id=sponsor.event_id,
                                            makerspace_id=sponsor.makerspace_id)


def projection(sponsor):
    return {
        "id": sponsor.pk, "event_id": sponsor.event_id, "version": sponsor.version,
        "label": sponsor.label, "active": sponsor.active,
        "track_ids": list(tracks_for(sponsor).order_by("track_id").values_list("track_id", flat=True)),
    }


def save_sponsor(*, event, actor, payload, sponsor_id=None, delete=False):
    fields = dict(payload)
    operation_id = fields.pop("operation_id")
    version = fields.pop("expected_version")
    track_ids = fields.pop("track_ids", None)

    def target(locked):
        return get_object_or_404(sponsors_for(locked).select_for_update(), pk=sponsor_id)

    def mutate(locked, live_actor):
        if delete:
            sponsor = target(locked)
            result = {"id": sponsor.pk}
            try:
                # The finance link cascades at the model level. Preserve it here
                # along with the explicitly protected programme references.
                if hasattr(sponsor, "space_sponsor_link"):
                    raise ProtectedError("EventSponsor has a finance link", [sponsor])
                record(live_actor, action, makerspace=locked.makerspace, target=sponsor,
                       meta={"event_id": locked.pk, "version": sponsor.version})
                sponsor.delete()
            except ProtectedError as exc:
                raise ProgrammeError("sponsor_in_use", gettext("This sponsor is in use. Set it inactive instead.")) from exc
            return result

        if track_ids is not None:
            allowed = set(HackathonTrack.objects.filter(event=locked, pk__in=track_ids).values_list("pk", flat=True))
            if allowed != set(track_ids):
                raise ProgrammeError("invalid_input", gettext("Choose tracks belonging to this event."), status=400)
        sponsor = commands.changed(target(locked), **fields) if sponsor_id else commands.new_row(EventSponsor, locked, **fields)
        if track_ids is not None:
            current = tracks_for(sponsor)
            existing = set(current.values_list("track_id", flat=True))
            current.exclude(track_id__in=track_ids).delete()
            EventSponsorTrack.objects.bulk_create([
                EventSponsorTrack(event=locked, makerspace_id=locked.makerspace_id, sponsor=sponsor, track_id=track_id)
                for track_id in sorted(set(track_ids) - existing)
            ])
        record(live_actor, action, makerspace=locked.makerspace, target=sponsor,
               meta={"event_id": locked.pk, "version": sponsor.version})
        return projection(sponsor)

    action = "event.programme.sponsor_deleted" if delete else (
        "event.programme.sponsor_updated" if sponsor_id else "event.programme.sponsor_created")
    return execute_command(event=event, actor=actor, permission=None, command=action,
        payload={**payload, "sponsor_id": sponsor_id}, expected_version=version, operation_id=operation_id,
        version_getter=lambda locked: target(locked).version if sponsor_id else 0, execute=mutate,
        capability_command="programme.commands.execute_command")
