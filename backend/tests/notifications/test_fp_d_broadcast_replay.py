from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces import notifications_p2_broadcasts
from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
from apps.notifications.models_broadcasts import MemberBroadcast
from tests.makerspaces.test_membership_plans import plan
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


def add_current_plan(space, recipient):
    member_plan = plan(space)
    now = timezone.now()
    MembershipTerm.objects.create(
        membership=MakerspaceMembership.objects.get(makerspace=space, user=recipient),
        plan=member_plan, starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=1),
    )
    return member_plan


def test_identical_resend_returns_the_original_count_without_new_notices_or_audit(clock, monkeypatch):
    fanout = Mock(wraps=notifications_p2_broadcasts.notify_broadcast)
    monkeypatch.setattr(notifications_p2_broadcasts, "notify_broadcast", fanout)
    space, actor, recipient = world("fp-d-broadcast-replay")
    client = authenticated_client(actor)
    member_plan = add_current_plan(space, recipient)
    message = {**MESSAGE, "plan_id": member_plan.pk}
    first = send(client, space, body=message)
    assert first["recipients"] == 1
    assert AuditLog.objects.get(makerspace=space, action="notification.broadcast_created").meta == {
        "recipient_count": 1, "segment": {"plan_id": member_plan.pk},
    }
    assert_delivery_count(space, 1)

    clock(timedelta(minutes=9))
    replay = send(client, space, body={**message, "plan_id": str(member_plan.pk)}, replayed=True)
    assert replay == {**first, "replayed": True}
    assert_delivery_count(space, 1)

    MakerspaceMembership.objects.filter(makerspace=space, user=recipient).update(receives_notifications=False)
    assert send(client, space, body=message, replayed=True) == {**first, "replayed": True}
    assert_delivery_count(space, 1)
    fanout.assert_called_once_with(
        MemberBroadcast.objects.get(pk=first["broadcast"]["id"]),
        user_id=recipient.pk, segment={"plan_id": member_plan.pk},
    )


def test_same_message_to_a_different_segment_creates_a_broadcast_and_notifies_that_segment(clock):
    space, actor, recipient = world("fp-d-broadcast-segment")
    other = make_member("fp-d-broadcast-unsegmented", space, membership_role="member", role="requester")
    member_plan = add_current_plan(space, recipient)
    client = authenticated_client(actor)

    first = send(client, space)
    clock(timedelta(minutes=1))
    second = send(client, space, body={**MESSAGE, "plan_id": member_plan.pk})

    first_id, second_id = first["broadcast"]["id"], second["broadcast"]["id"]
    assert first_id != second_id
    assert (first["recipients"], second["recipients"]) == (2, 1)
    assert MemberBroadcast.objects.filter(makerspace=space).count() == 2
    deliveries = NotificationEnvelope.objects.filter(makerspace=space, source_kind="membership.broadcast")
    assert sorted(deliveries.values_list("source_id", "recipient_id")) == sorted([
        (str(first_id), recipient.pk), (str(first_id), other.pk), (str(second_id), recipient.pk),
    ])


def test_broadcast_with_no_segment_in_its_audit_is_not_replayed():
    space, actor, _ = world("fp-d-broadcast-legacy")
    prior = MemberBroadcast.objects.create(makerspace=space, created_by=actor, **MESSAGE)
    audit.record(actor, "notification.broadcast_created", makerspace=space, target=prior, meta={"recipient_count": 1})

    fresh = send(authenticated_client(actor), space)

    assert fresh["broadcast"]["id"] != prior.pk
    assert fresh["recipients"] == 1
    assert MemberBroadcast.objects.filter(makerspace=space).count() == 2
    assert NotificationEnvelope.objects.filter(
        makerspace=space, source_kind="membership.broadcast", source_id=str(fresh["broadcast"]["id"]),
    ).count() == 1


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
