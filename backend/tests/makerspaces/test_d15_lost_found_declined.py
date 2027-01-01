"""d15 F4: a declined lost property claim is told to the claimant, without any detail of the item."""
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from apps.makerspaces import notifications_lost_found as notices

SPACE = SimpleNamespace(pk=1, name="Rivera Lab", slug="rivera")


def test_the_claimant_is_told_and_no_detail_of_the_item_is_said(monkeypatch):
    queued = Mock()
    monkeypatch.setattr(notices, "fanout", queued)
    monkeypatch.setattr(notices, "local_link", lambda *_: "/m/rivera")
    item = SimpleNamespace(pk=3, makerspace=SPACE, description="Red Sony headphones", found_location="bench 2")
    claimant = SimpleNamespace(pk=8)

    notices.notify_declined_claim.__wrapped__(item, claimant, "2027-01-01T00:00:00")

    sent = queued.call_args.kwargs
    assert sent["owner"] is claimant and sent["staff"] is None
    message = sent["own"]()
    assert "Sony" not in message["text"] + message["subject"] and "bench" not in message["text"]


@pytest.mark.parametrize(("recipient", "asking", "got_it", "expected"), [
    (8, None, None, True), (9, None, None, False), (8, 8, None, False), (8, None, 8, False), (8, 9, None, True),
])
def test_delivery_is_to_the_claimant_while_it_is_true(monkeypatch, recipient, asking, got_it, expected):
    item = SimpleNamespace(makerspace=SPACE, claim_requested_by_id=asking, claimed_by_id=got_it, status="found")
    rows = MagicMock()
    rows.select_related.return_value.filter.return_value.first.return_value = item
    monkeypatch.setattr(notices.rbac, "scope_notification_policy", lambda *_, **__: rows)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space, **_more: True)
    monkeypatch.setattr("apps.makerspaces.lost_found_services.board_on", lambda _space: True)
    envelope = SimpleNamespace(source_id="3", makerspace_id=1, recipient_id=recipient, audience="requester",
                               context={"claimant_id": 8})

    assert notices.eligible(envelope) is expected


@pytest.mark.parametrize(("asking", "got_it", "told"), [
    (8, 9, 1),  # handed to another member
    (8, None, 1),  # disposed of, or handed to a named visitor
    (8, 8, 0),  # handed to the claimant
    (None, 9, 0),  # nobody was waiting
])
def test_who_still_waits_when_the_item_goes(monkeypatch, asking, got_it, told):
    from apps.makerspaces import lost_found_services as board

    closed = Mock()
    monkeypatch.setattr(notices, "notify_closed_claim", closed)
    item = SimpleNamespace(claim_requested_by_id=asking, claim_requested_by=SimpleNamespace(pk=asking),
                           claimed_by=SimpleNamespace(pk=got_it) if got_it else None,
                           updated_at=date(2027, 1, 1))

    board._tell_pending_claimant(item)

    assert closed.call_count == told


def test_the_closed_claim_says_nothing_of_the_item_or_the_other_person(monkeypatch):
    queued = Mock()
    monkeypatch.setattr(notices, "fanout", queued)
    monkeypatch.setattr(notices, "local_link", lambda *_: "/m/rivera")
    item = SimpleNamespace(pk=3, makerspace=SPACE, description="Red Sony headphones", claimed_by_name="Sam Visitor")

    notices.notify_closed_claim.__wrapped__(item, SimpleNamespace(pk=8), "mark")

    message = queued.call_args.kwargs["own"]()
    words = message["subject"] + message["text"]
    assert not any(word in words for word in ("Sony", "Sam", "disposed", "handed"))


@pytest.mark.parametrize(("got_it", "status", "expected"), [(9, "claimed", True), (None, "disposed", True),
                                                             (8, "claimed", False), (None, "found", False)])
def test_the_closed_claim_notice_is_sent_while_it_is_true(monkeypatch, got_it, status, expected):
    item = SimpleNamespace(makerspace=SPACE, claim_requested_by_id=8, claimed_by_id=got_it, status=status)
    rows = MagicMock()
    rows.select_related.return_value.filter.return_value.first.return_value = item
    monkeypatch.setattr(notices.rbac, "scope_notification_policy", lambda *_, **__: rows)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space, **_more: True)
    monkeypatch.setattr("apps.makerspaces.lost_found_services.board_on", lambda _space: True)
    envelope = SimpleNamespace(source_id="3", makerspace_id=1, recipient_id=8, audience="requester",
                               context={"claimant_id": 8, "closed": True})

    assert notices.eligible(envelope) is expected


@pytest.mark.django_db(transaction=True)
def test_declining_a_claim_queues_one_notice_for_the_claimant():
    from apps.integrations.models import NotificationEnvelope
    from apps.makerspaces import lost_found_services as board
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.models_lost_found import LostFoundItem
    from tests.makerspaces.l4_helpers import features_on
    from tests.makerspaces.test_membership_j1 import manager, member_role, space, user

    place = space("d15-lost")
    features_on(place, "lost_found")
    staff, person = manager(place, "d15-lost-manager"), user("d15-lost-member")
    MakerspaceMembership.objects.create(makerspace=place, user=person, assigned_role=member_role(place), status="active")
    item = LostFoundItem.objects.create(makerspace=place, description="Umbrella", logged_by=staff,
                                        found_on=date(2027, 1, 1))
    board.request_claim(person, place, item.pk, note="mine")

    board.decline_claim(staff, place.pk, item.pk)

    assert NotificationEnvelope.objects.filter(event="lost_found_claim_declined", recipient=person).count() == 1
