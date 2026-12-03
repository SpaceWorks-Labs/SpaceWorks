from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import MakerspaceMembership
from apps.notifications.models_broadcasts import MemberBroadcast
from tests.notifications.test_broadcasts import url, world
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db
MESSAGE = {"title": "Room change", "body": "Meet in the annex."}


@pytest.fixture
def clock(monkeypatch):
    current = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: current)

    def advance(delta):
        nonlocal current
        current += delta

    return advance


def send(client, space, *, body=MESSAGE, replayed=False):
    response = client.post(url(space), body, format="json")
    assert (response.status_code, response.data.get("code")) == (201, None)
    assert response.data["replayed"] is replayed
    return response.data


def assert_delivery_count(space, count):
    assert MemberBroadcast.objects.filter(makerspace=space).count() == count
    assert AuditLog.objects.filter(makerspace=space, action="notification.broadcast_created").count() == count
    assert NotificationEnvelope.objects.filter(makerspace=space, source_kind="membership.broadcast").count() == count


def test_identical_resend_returns_the_original_count_without_new_notices_or_audit(clock):
    space, actor, recipient = world("fp-d-broadcast-replay")
    client = authenticated_client(actor)
    first = send(client, space)
    assert first["recipients"] == 1
    assert_delivery_count(space, 1)
    MakerspaceMembership.objects.filter(makerspace=space, user=recipient).update(receives_notifications=False)
    clock(timedelta(minutes=9))
    replay = send(client, space, replayed=True)
    assert replay == {**first, "replayed": True}
    assert_delivery_count(space, 1)


def test_identical_resend_after_ten_minutes_creates_a_new_broadcast(clock):
    space, actor, _ = world("fp-d-broadcast-expired")
    client = authenticated_client(actor)
    first = send(client, space)
    clock(timedelta(minutes=10, seconds=1))
    second = send(client, space)
    assert second["broadcast"]["id"] != first["broadcast"]["id"]
    assert_delivery_count(space, 2)


def test_different_body_creates_a_new_broadcast_within_the_window(clock):
    space, actor, _ = world("fp-d-broadcast-body")
    client = authenticated_client(actor)
    first = send(client, space)
    second = send(client, space, body={**MESSAGE, "body": "Meet in the workshop."})
    assert second["broadcast"]["id"] != first["broadcast"]["id"]
    assert_delivery_count(space, 2)


def test_a_different_sender_does_not_replay_another_senders_broadcast(clock):
    space, actor, _ = world("fp-d-broadcast-actor")
    other = make_member("fp-d-broadcast-other-actor", space)
    first = send(authenticated_client(actor), space)
    second = send(authenticated_client(other), space)
    assert second["broadcast"]["id"] != first["broadcast"]["id"]
    assert_delivery_count(space, 2)
