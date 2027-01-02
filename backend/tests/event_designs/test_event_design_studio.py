"""EVENT-DESIGNS (decision 999): the studio badge start, the live event fields and "preview with a real attendee"."""
from datetime import datetime, timezone as utc
from io import BytesIO
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from pypdf import PdfReader

from apps.card_designs import designs, holder_samples, resolution
from apps.card_designs.badge_source import is_locked
from apps.card_designs.models import CardDesign
from apps.events import id_cards
from apps.events.badge_live_fields import LIVE_TAGS, live_values
from apps.events.id_cards_tickets import ticket_values
from apps.events.models import Event, EventIdCard, EventRegistration, EventTicketType
from tests.l3_local.helpers import card_space, client, custom_staff, manager, member

pytestmark = pytest.mark.django_db
FEATURES = ("events.id_cards", "events.badge_designer", "events.role_badges", "events.ticket_designs")


def _world(slug):
    space = card_space(slug, features=FEATURES)
    now = timezone.now()
    event = Event.objects.create(makerspace=space, title="Build Night", location="Main Hall", status="published",
                                 starts_at=now + timezone.timedelta(days=1), ends_at=now + timezone.timedelta(days=1, hours=2))
    user, _membership = member(space, "guest")
    registration = EventRegistration.objects.create(event=event, member=user, name="Priya Raman", email=user.email,
                                                    status=EventRegistration.Status.REGISTERED)
    return space, event, manager(space), registration


def _start(user, event, role="attendee", **body):
    return client(user).post(f"/api/v1/admin/events/{event.pk}/badge-designs/{role}", body, format="json")


def test_a_studio_badge_is_a_free_canvas_with_the_badge_layers_and_can_gain_a_back():
    _space, event, sm, _registration = _world("edst-start")
    response = _start(sm, event, engine="studio")
    assert response.status_code == 200
    design = CardDesign.objects.get(pk=response.json()["design"]["id"])
    assert not is_locked(design.document) and response.json()["design"]["badge_format"] is None
    kinds = {layer["kind"] for layer in design.document["front"]["layers"]}
    assert "checkin_qr" in kinds and "data_field" in kinds
    assert design.document["back_enabled"] is False
    two_sided = {**design.document, "back_enabled": True, "back": {**design.document["front"], "layers": []}}
    saved = designs.save(sm, design, two_sided, expected_revision=design.revision)
    assert saved.document["back_enabled"] is True  # a badge is double-sided, unlike a ticket
    roles = client(sm).get(f"/api/v1/admin/events/{event.pk}/badge-designs").json()["roles"]
    assert {row["role"]: row["format"] for row in roles}["attendee"] == "free_canvas"


def test_the_default_start_is_still_the_structured_badge_and_an_unknown_engine_is_refused():
    _space, event, sm, _registration = _world("edst-default")
    assert _start(sm, event).json()["design"]["badge_format"] == "badge_v1"
    assert _start(sm, event, "attendee", engine="nope").status_code == 400


def test_replacing_a_structured_badge_with_a_studio_one_is_explicit_and_a_role_copies_the_studio_design():
    _space, event, sm, _registration = _world("edst-restart")
    assert _start(sm, event).json()["design"]["badge_format"] == "badge_v1"
    assert _start(sm, event, "attendee", restart=True).json()["design"]["badge_format"] == "badge_v1"
    swapped = _start(sm, event, "attendee", restart=True, engine="studio")
    assert swapped.status_code == 200 and swapped.json()["design"]["badge_format"] is None
    crew = _start(sm, event, "crew", engine="studio")
    assert crew.status_code == 200 and crew.json()["created"] is True and crew.json()["design"]["badge_format"] is None
    base = CardDesign.objects.get(pk=swapped.json()["design"]["id"])
    assert CardDesign.objects.get(pk=crew.json()["design"]["id"]).document["front"] == base.document["front"]


def test_a_studio_start_needs_the_same_authority_and_switch_as_the_badge_designer():
    space, event, sm, _registration = _world("edst-authority")
    plain = member(space, "plain")[0]
    assert _start(plain, event, engine="studio").status_code in (403, 404)
    space.enabled_features = [feature for feature in space.enabled_features if feature != "events.badge_designer"]
    space.save(update_fields=["enabled_features", "updated_at"])
    assert _start(sm, event, engine="studio").status_code == 404


def test_live_event_fields_are_computed_only_for_tags_the_design_prints_in_the_space_clock():
    space, event, _sm, registration = _world("edst-live")
    assert live_values(event, registration, {"name", "email"}) == {}
    values = live_values(event, registration, set(LIVE_TAGS))
    assert set(values) == set(LIVE_TAGS)
    assert values["venue"] == "Main Hall" and values["ticket_type"] == "" and values["seat"] == "" and values["zone"] == ""
    assert "–" in values["time"]
    local = event.starts_at.astimezone(ZoneInfo(event.timezone_name))
    assert values["date"] == f"{local.day} {local:%b %Y}"
    assert live_values(event, registration, {"seat"}) == {"seat": ""}


def test_the_ticket_carries_its_type_seat_and_zone_without_changing_its_other_values():
    _space, event, _sm, registration = _world("edst-ticket-values")
    values = ticket_values(registration)
    assert {"ticket_type", "seat", "zone", "date", "time", "venue", "price", "order", "team"} <= set(values)
    assert values["name"] == "Priya Raman" and values["number"] == f"EV-{event.pk}-{registration.pk}"


def test_preview_with_a_real_attendee_lists_this_events_registrations_for_a_ticket_design():
    space, event, sm, registration = _world("edst-ticket-holders")
    design, _ = resolution.get_or_create(space, "event_ticket", actor=sm, event=event)
    api = client(sm)
    rows = api.get(f"/api/v1/admin/card-designs/{design.pk}/holders").json()
    assert [row["id"] for row in rows] == [registration.pk] and rows[0]["kind"] == "event_ticket"
    body = api.get(f"/api/v1/admin/card-designs/{design.pk}/holders/{registration.pk}").json()
    assert body["values"]["name"] == "Priya Raman" and body["values"]["venue"] == "Main Hall"
    for sensitive in ("blood_group", "emergency_contact", "email"):
        assert sensitive not in body["values"]
    shown = api.post(f"/api/v1/admin/card-designs/{design.pk}/preview",
                     {"document": design.document, "format": "png", "holder_id": registration.pk}, format="json")
    assert shown.status_code == 200 and shown.content[:4] == b"\x89PNG"


def test_a_cancelled_or_foreign_registration_and_a_stranger_cannot_be_previewed():
    space, event, sm, registration = _world("edst-ticket-scope")
    design, _ = resolution.get_or_create(space, "event_ticket", actor=sm, event=event)
    _other_space, _other_event, _other_sm, other = _world("edst-ticket-scope-b")
    api = client(sm)
    assert api.get(f"/api/v1/admin/card-designs/{design.pk}/holders/{other.pk}").status_code == 404
    EventRegistration.objects.filter(pk=registration.pk).update(status=EventRegistration.Status.CANCELLED)
    assert api.get(f"/api/v1/admin/card-designs/{design.pk}/holders/{registration.pk}").status_code == 404
    assert api.get(f"/api/v1/admin/card-designs/{design.pk}/holders").json() == []
    door = custom_staff(space, ["handover"], "door")
    assert client(door).get(f"/api/v1/admin/card-designs/{design.pk}/holders").status_code in (403, 404)


def test_a_ticket_type_design_previews_only_its_own_ticket_type_holders():
    space, event, sm, registration = _world("edst-ticket-type")
    kind = EventTicketType.objects.create(makerspace=space, event=event, name="VIP")
    design, _ = resolution.get_or_create(space, "event_ticket", actor=sm, event=event, ticket_type=kind)
    assert holder_samples.holders(design)[1] == []
    EventRegistration.objects.filter(pk=registration.pk).update(ticket_type=kind)
    assert [row.pk for row in holder_samples.holders(design)[1]] == [registration.pk]


def test_a_badge_preview_computes_the_live_fields_of_a_draft_that_is_not_published_yet():
    space, event, sm, registration = _world("edst-badge-draft")
    design, _ = resolution.get_or_create(space, "event_card", actor=sm, event=event)
    designs.publish(sm, design)
    id_cards.reconcile_event(event.pk)
    card = EventIdCard.objects.get(registration=registration)
    body = client(sm).get(f"/api/v1/admin/card-designs/{design.pk}/holders/{card.pk}").json()
    assert body["kind"] == "event_card"
    assert {"date", "time", "venue", "ticket_type", "seat", "zone"} <= set(body["values"])
    assert body["values"]["venue"] == "Main Hall"


def test_badge_date_and_time_use_the_event_clock_across_dst_and_fall_back_to_the_space_clock():
    space, event, _sm, registration = _world("edst-clock")
    space.timezone = "Asia/Kolkata"
    space.save(update_fields=["timezone", "updated_at"])
    event.timezone_name = "America/New_York"
    before, after = datetime(2026, 3, 7, 17, 0, tzinfo=utc.utc), datetime(2026, 3, 9, 17, 0, tzinfo=utc.utc)  # DST starts 8 Mar
    for start, wanted in ((before, ("7 Mar 2026", "12:00 – 13:00")), (after, ("9 Mar 2026", "13:00 – 14:00"))):
        event.starts_at, event.ends_at = start, start + timezone.timedelta(hours=1)
        values = live_values(event, registration, {"date", "time"})
        assert (values["date"], values["time"]) == wanted  # the event's New York clock, not the space's Kolkata one
    event.starts_at = datetime(2026, 3, 7, 22, 0, tzinfo=utc.utc)  # 03:30 next day in Kolkata, 17:00 in New York
    event.ends_at = event.starts_at + timezone.timedelta(hours=1)
    assert live_values(event, registration, {"date"})["date"] == "7 Mar 2026"
    event.timezone_name = ""  # no event clock: the space's
    assert live_values(event, registration, {"date"})["date"] == "8 Mar 2026"
    event.timezone_name = "Not/AZone"
    assert live_values(event, registration, {"time"})["time"] == "03:30 – 04:30"


def test_the_ticket_and_the_badge_print_the_same_date_and_time():
    _space, event, _sm, registration = _world("edst-one-clock")
    event.timezone_name = "Pacific/Auckland"
    event.save(update_fields=["timezone_name"])
    registration.refresh_from_db()
    ticket = ticket_values(registration)
    badge = live_values(registration.event, registration, {"date", "time", "venue"})
    assert (ticket["date"], ticket["time"], ticket["venue"]) == (badge["date"], badge["time"], badge["venue"])


def test_a_legacy_two_sided_ticket_prints_one_page_immediately_without_a_re_save():
    from apps.card_designs.default_templates import build
    from apps.card_designs.layout import normalize_document
    from apps.events.id_cards_tickets import render_ticket
    space, event, sm, registration = _world("edst-legacy-ticket")
    design, _ = resolution.get_or_create(space, "event_ticket", actor=sm, event=event)
    legacy = normalize_document(build("event_pass", "event_ticket"), check_contrast=False)
    assert legacy["back_enabled"] is True and legacy["back"]["layers"]  # the shipped pass was two-sided
    CardDesign.objects.filter(pk=design.pk).update(document=legacy, published_document=legacy, published_revision=design.revision,
                                                  published_at=timezone.now(), status="published")  # stored as before, never re-saved
    _name, pdf, _kind = render_ticket(registration)
    assert len(PdfReader(BytesIO(pdf)).pages) == 1
    assert CardDesign.objects.get(pk=design.pk).published_document["back_enabled"] is True  # stored data untouched
    assert resolution.resolve(space.pk, "event_ticket", event_id=event.pk)[0]["back_enabled"] is False
    assert resolution.resolve(space.pk, "event_card", event_id=event.pk)[0]["back_enabled"] is True  # badges keep a back
