"""B04 F7 (tier chaining) and F8 (roster search by display name)."""
import pytest

from apps.events.models import EventRegistration
from apps.events.ticket_tiers import blocked_tiers
from apps.events.ticketing import create_ticket
from apps.events.views_admin_registrations import _filtered_registrations
from tests.events.orders_helpers import ticketed_event, verified

pytestmark = pytest.mark.django_db


def test_a_tier_with_fewer_seats_left_than_one_ticket_holds_opens_the_next():
    _space, event, staff, first = ticketed_event(ticket_capacity=10, seats_per_ticket=4, tier_group="early", tier_rank=1)
    second = create_ticket(event, actor=staff, name="Regular", amount=20, capacity=0, tier_group="early", tier_rank=2)
    assert second.pk in blocked_tiers(event)
    for number in range(8):
        EventRegistration.objects.create(event=event, ticket_type=first, name=str(number), status="registered",
                                         email=f"seat{number}@example.test", registration_audience="accounts")
    assert second.pk not in blocked_tiers(event)


def test_roster_search_finds_a_display_name():
    _space, event, _staff, _ticket = ticketed_event(amount=0)
    member = verified("plain-username")
    member.display_name = "Zarathustra Quill"
    member.save(update_fields=["display_name"])
    row = EventRegistration.objects.create(event=event, member=member, name="x", email=member.email,
                                           status="registered", registration_audience="accounts")
    found = _filtered_registrations(EventRegistration.objects.filter(event=event), {"q": "Zarathustra"})
    assert [item.pk for item in found] == [row.pk]


def test_checks_past_the_cursor_come_first(monkeypatch):
    """B04 F10: the order rotates, so twenty unreachable repositories cannot starve the twenty-first."""
    from unittest.mock import MagicMock
    from django.utils import timezone
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    from apps.events.submissions.stage_integrity import due_checks

    rows = MagicMock()
    for name in ("filter", "annotate", "select_related", "order_by"):
        getattr(rows, name).return_value = rows
    monkeypatch.setattr(SubmissionIntegrityCheck, "objects", rows)
    due_checks(object(), timezone.now(), after=20)
    order, tiebreak = rows.order_by.call_args.args
    assert tiebreak == "pk" and order.cases[0].condition.children == [("pk__gt", 20)]
