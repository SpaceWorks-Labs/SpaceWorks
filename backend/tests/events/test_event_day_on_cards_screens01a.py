"""screens-01a-r6: a ticket and an event card end on the event's own calendar day. No database."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from apps.events import id_cards_holder, id_cards_tickets

# 02:00 on 28 October in Kolkata is still 27 October in the space's Lisbon.
END = datetime(2026, 10, 27, 20, 30, tzinfo=timezone.utc)


def _registration():
    space = NS(pk=3, name="Forge", timezone="Europe/Lisbon", branding_config={})
    event = NS(pk=7, title="Night build", makerspace=space, timezone_name="Asia/Kolkata", ends_at=END)
    return NS(pk=9, name="Ada", event=event, ticket_type_id=None, created_at=END)


def test_a_ticket_is_valid_until_the_events_own_day(monkeypatch):
    monkeypatch.setattr(id_cards_tickets, "merge_values", lambda registration: {})
    monkeypatch.setattr("apps.events.contributions.crew_reads.crew_labels", lambda event, ids: {})
    assert id_cards_tickets.ticket_values(_registration())["valid_until"] == "28 Oct 2026"


def test_an_event_card_is_valid_until_the_events_own_day(monkeypatch):
    row = _registration()
    card = NS(event=row.event, makerspace=row.event.makerspace, registration=row, event_id=7, registration_id=9,
              printed_name="Ada", get_role_display=lambda: "Attendee", valid_until=END, issued_at=END,
              _render_team=("", ""))
    monkeypatch.setattr(id_cards_holder, "_organisers", lambda event: [])
    monkeypatch.setattr(id_cards_holder, "_printed_tags", lambda card: set())
    monkeypatch.setattr("apps.card_designs.tokens.live", lambda kind, card: None)
    monkeypatch.setattr("apps.events.badge_snapshot.projection", lambda *args, **kwargs: {})
    assert id_cards_holder.snapshot(card)["valid_until"] == "28 Oct 2026"
