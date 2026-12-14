"""Staff stream rechecks read the selected revision snapshot inside their own read admission.

A streamed response re-authorizes every chunk after the request entry has ended, in a fresh
strict scope with no request grant (``runtime_responses.http_entry``). The private answers
snapshot therefore cannot rely on the request's admission: each read admits itself.
"""
import json
from contextlib import contextmanager

from django.http import Http404

from apps.events import event_authority
from apps.events.models import Event
from apps.events.services_write_boundary import read_boundary

from .response_models import StageFormResponse


@contextmanager
def selected_snapshot(actor, event, asset, revision):
    """Keep the read admission live while checking and projecting the selected revision."""
    def standing(fresh):
        if not event_authority.visible_events(actor, Event.objects.filter(pk=fresh.pk)).exists():
            raise Http404()

    with read_boundary(event, actor=actor, command="staged_forms.views_member.owner_read", revalidate=standing,
                       context={"owner_member_id": asset.owner_member_id,
                                "read_subject": ("stage_file", asset.pk, asset.owner_member_id)}):
        response = StageFormResponse.objects.get(pk=asset.response_id, event_id=event.pk, assignment_id=asset.assignment_id)
        selected = response.submitted_revisions.get(revision=revision)
        yield selected, json.loads(selected.answers_snapshot)
