"""The member activity payload tells the member whether review/speaker links matter, from OWN rows only."""
import pytest
from django.urls import reverse

from apps.events.hackathons.admission_stage_models import AdmissionStage, AdmissionStageReviewer
from apps.events.models import EventSpeaker
from tests.events.collab_helpers import make_event, make_member, make_space
from tests.module_helpers import disable_module
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _activity(space, person):
    return authenticated_client(person).get(reverse("member-activity", args=[space.pk]))


def _space(slug):
    return make_space(slug)  # a new space ships with its modules on


def test_counts_only_the_callers_own_open_stage_and_speaker_rows():
    space = _space("roles-own")
    me, other = make_member(space, "me"), make_member(space, "other")
    event = make_event(space)
    stage = AdmissionStage.objects.create(event=event, position=1, name="Screen", state="open")
    closed = AdmissionStage.objects.create(event=event, position=2, name="Done", state="closed")
    for row in (stage, closed):
        AdmissionStageReviewer.objects.create(stage=row, reviewer=me)
    AdmissionStageReviewer.objects.create(stage=stage, reviewer=other)
    EventSpeaker.objects.create(makerspace=space, event=event, user=me, display_name="Me")
    assert _activity(space, me).data["event_roles"] == {"application_review_stages": 1, "speaker_slots": 1}
    nothing = _activity(space, other).data["event_roles"]
    assert nothing == {"application_review_stages": 1, "speaker_slots": 0}
    third = make_member(space, "third")
    assert _activity(space, third).data["event_roles"] == {"application_review_stages": 0, "speaker_slots": 0}


def test_rows_in_another_space_never_count_and_events_off_omits_the_block():
    home, away = _space("roles-home"), _space("roles-away")
    me = make_member(home, "dual")
    make_member(away, "dual", user=me)
    event = make_event(away)
    stage = AdmissionStage.objects.create(event=event, position=1, name="Away", state="open")
    AdmissionStageReviewer.objects.create(stage=stage, reviewer=me)
    EventSpeaker.objects.create(makerspace=away, event=event, user=me, display_name="Away")
    assert _activity(home, me).data["event_roles"] == {"application_review_stages": 0, "speaker_slots": 0}
    assert _activity(away, me).data["event_roles"]["application_review_stages"] == 1
    disable_module(home, "events")
    assert "event_roles" not in _activity(home, me).data
