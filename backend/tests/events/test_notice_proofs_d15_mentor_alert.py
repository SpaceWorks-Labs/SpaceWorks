"""D15 (decision 626): the Mentor Desk room alert `mentor_help_alert` posts once per (request, chosen room), never otherwise."""
import pytest

from apps.events.mentoring import chat_alerts
from apps.events.models_r2_l2 import MentorAlertRoute
from tests.l2_local.helpers import off, on
from tests.l2_local.test_mentor_chat_alerts import PAYLOAD, intent, setup

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]


def test_a_new_help_request_posts_once_to_the_chosen_room_and_refusals_post_none(monkeypatch):
    space, staff, event, room, _foreign, _sent, _audits = setup(monkeypatch)
    posted = []
    monkeypatch.setattr("apps.integrations.dispatch_destination.deliver_text_to_destination",
        lambda space, destination, **kw: posted.append((destination.pk, kw["event"], kw["reference"])) or (True, ""))
    MentorAlertRoute.objects.create(event=event, makerspace=space, destination=room, created_by=staff)
    off(space, "events.mentor_chat_alerts")
    assert chat_alerts.post_help_alert(intent(space), event, PAYLOAD, (1,)) == 0
    on(space, "events.hackathons", "events.mentoring", "events.mentor_chat_alerts")
    assert chat_alerts.post_help_alert(intent(space), event, PAYLOAD, ()) == 0  # nobody on shift
    assert chat_alerts.post_help_alert(intent(space, "attention"), event, PAYLOAD, (1,)) == 0  # not a new request
    assert posted == []
    assert chat_alerts.post_help_alert(intent(space), event, PAYLOAD, (1,)) == 1
    assert posted == [(room.pk, "mentor_help_alert", f"help-7-{room.pk}")]  # only the chosen room, never the foreign one
    monkeypatch.setattr(chat_alerts, "_already_posted", lambda intent, destination: True)
    assert chat_alerts.post_help_alert(intent(space), event, PAYLOAD, (1,)) == 0  # the same (request, room) is never reposted
    assert len(posted) == 1
