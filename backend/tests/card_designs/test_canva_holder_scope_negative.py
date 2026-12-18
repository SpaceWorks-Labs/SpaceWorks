"""Card Studio (lane L1, the L3 scope negatives): the holder `values` route answers only for people this very design prints, and
only for staff who may edit it. Outside the design's space, event or action it is a refusal, never a leak."""
import pytest
from django.utils import timezone

from apps.card_designs import designs, resolution
from apps.events import id_cards
from apps.events.models import Event, EventIdCard
from tests.l3_local.helpers import card_space, client, custom_staff, issue, manager, member
from tests.l3_local.test_event_cards import _event, _registration

pytestmark = pytest.mark.django_db


def _url(design, holder_id):
    return f"/api/v1/admin/card-designs/{design.pk}/holders/{holder_id}"


def test_an_event_design_previews_only_its_own_events_cards():
    space, event_a = _event("cvn-ev")
    now = timezone.now()
    event_b = Event.objects.create(makerspace=space, title="Other night", starts_at=now - timezone.timedelta(hours=1),
                                   ends_at=now + timezone.timedelta(hours=3), status="published")
    sm = manager(space)
    _user_a, reg_a = _registration(space, event_a, "ann")
    _user_b, reg_b = _registration(space, event_b, "bea")
    design_a, _ = resolution.get_or_create(space, "event_card", actor=sm, event=event_a)
    design_b, _ = resolution.get_or_create(space, "event_card", actor=sm, event=event_b)
    designs.publish(sm, design_a)
    designs.publish(sm, design_b)
    id_cards.reconcile_event(event_a.pk)
    id_cards.reconcile_event(event_b.pk)
    card_a = EventIdCard.objects.get(registration=reg_a)
    card_b = EventIdCard.objects.get(registration=reg_b)
    api = client(sm)
    assert api.get(_url(design_a, card_a.pk)).status_code == 200
    assert api.get(_url(design_a, card_b.pk)).status_code == 404   # another event of the same space
    assert api.get(_url(design_b, card_b.pk)).status_code == 200


def test_staff_without_the_card_action_are_refused():
    space = card_space("cvn-act")
    sm = manager(space)
    card = issue(space, member(space)[1], sm)
    design, _ = resolution.get_or_create(space, "member_cards", actor=sm)
    inventory = custom_staff(space, ["inventory_manager"], "inv")
    assert client(inventory).get(_url(design, card.pk)).status_code == 403


def test_an_ordinary_member_cannot_read_anyones_values():
    space = card_space("cvn-mem")
    sm = manager(space)
    other, membership = member(space, "other")
    card = issue(space, membership, sm)
    design, _ = resolution.get_or_create(space, "member_cards", actor=sm)
    reader, _m = member(space, "reader")
    assert client(reader).get(_url(design, card.pk)).status_code in (403, 404)
    assert client(other).get(_url(design, card.pk)).status_code in (403, 404)


def test_a_design_of_another_space_is_invisible_to_this_spaces_staff():
    space = card_space("cvn-own")
    sm = manager(space)
    card = issue(space, member(space)[1], sm)
    design, _ = resolution.get_or_create(space, "member_cards", actor=sm)
    other_staff = manager(card_space("cvn-away"), "away")
    assert client(other_staff).get(_url(design, card.pk)).status_code in (403, 404)


def test_a_revoked_or_unknown_card_id_answers_404_like_any_other_miss():
    space = card_space("cvn-miss")
    sm = manager(space)
    card = issue(space, member(space)[1], sm)
    design, _ = resolution.get_or_create(space, "member_cards", actor=sm)
    assert client(sm).get(_url(design, card.pk + 9999)).status_code == 404
