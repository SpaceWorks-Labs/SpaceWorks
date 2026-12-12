"""ORACLE-BODY (decisions 733, 1235): a loan-context link to an event or booking the caller may not use reads like a missing id.

The PUT names `event_id` / `booking_id` in the body. An id in the caller's own space that the caller lacks the permission
for used to answer a bare "Not found." while a missing id answered "No Event matches the given query."; both are now the
same bare 404. The home control links a permitted row (rule 1215).
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking
from apps.events.models import Event
from tests.test_request_workflow import authenticated_client, make_hardware_request, make_member, make_product, make_space

pytestmark = pytest.mark.django_db
MISSING = 2_147_000_000


def _space(slug, module):
    space = make_space(slug)
    space.enabled_modules = list(set(space.enabled_modules or []) | {module, "request_workflow"})
    space.enabled_features = list(set(space.enabled_features or []) | {"loans.enabled"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    return space, make_hardware_request(space, make_product(space)), authenticated_client(make_member(f"{slug}-mgr", space))


def _same(a, b):
    assert (a.status_code, a.content) == (b.status_code, b.content), (a.content[:160], b.content[:160])
    assert a.status_code == 404, a.content[:160]


def test_an_event_without_the_registration_permission_reads_like_a_missing_event_orb(monkeypatch):
    from apps.events import event_authority, event_permissions
    space, req, api, = _space("orb-lc-event", "events")
    start = timezone.now() + timedelta(days=3)
    event = Event.objects.create(makerspace=space, title="Context", starts_at=start, ends_at=start + timedelta(hours=1))
    url = f"/api/v1/admin/makerspace/{space.pk}/requests/{req.pk}/event-context"
    empty = api.get(url)
    body = lambda pk: {"event_id": pk, "participant_registration_id": None,  # noqa: E731
                       "expected_generation": empty.data["generation"], "expected_revision": 0}
    assert api.put(url, body(event.pk), format="json").status_code == 200  # home control, live authority
    api.delete(url + f"?intended_event_id={event.pk}", {"expected_generation": empty.data["generation"], "expected_revision": 1},
               format="json")
    original = event_authority.can
    monkeypatch.setattr(event_authority, "can", lambda actor, ev, permission, **kw:
                        False if permission == event_permissions.MANAGE_REGISTRATIONS else original(actor, ev, permission, **kw))
    fresh = api.get(url)
    body2 = lambda pk: dict(body(pk), expected_generation=fresh.data["generation"], expected_revision=fresh.data["revision"])  # noqa: E731
    _same(api.put(url, body2(event.pk), format="json"), api.put(url, body2(MISSING), format="json"))


def test_a_booking_without_reservation_authority_reads_like_a_missing_booking_orb(monkeypatch):
    from apps.bookings import booking_authority
    space, req, api = _space("orb-lc-booking", "bookings")
    room = BookableSpace.objects.create(makerspace=space, name="Workshop")
    start = timezone.now() + timedelta(days=3)
    booking = Booking.objects.create(space=room, name="Member", email="member@example.test",
                                     starts_at=start, ends_at=start + timedelta(hours=1))
    url = f"/api/v1/admin/makerspace/{space.pk}/requests/{req.pk}/booking-context"
    empty = api.get(url)
    body = lambda pk: {"booking_id": pk, "expected_generation": empty.data["generation"], "expected_revision": 0}  # noqa: E731
    assert api.put(url, body(booking.pk), format="json").status_code == 200  # home control, live authority
    fresh = api.get(url)
    monkeypatch.setattr(booking_authority, "can", lambda *a, **k: False)
    body2 = lambda pk: dict(body(pk), expected_generation=fresh.data["generation"], expected_revision=fresh.data["revision"])  # noqa: E731
    _same(api.put(url, body2(booking.pk), format="json"), api.put(url, body2(MISSING), format="json"))
