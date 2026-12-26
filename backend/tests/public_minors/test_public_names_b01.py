"""B01 r2 F4: the room calendar and campaign supporters never name a minor without consent (no database)."""
from types import SimpleNamespace

import pytest

from apps.bookings import views_public
from apps.payments.donations import models as donation_models, wall


def fake(**methods):
    return SimpleNamespace(**methods)


@pytest.mark.parametrize(("withheld", "name"), [(set(), "Asha"), ({9}, None)])
def test_room_calendar_booker(monkeypatch, withheld, name):
    booking = fake(pk=1, member_id=9, name="Asha", starts_at=None, ends_at=None, status="confirmed")
    space = fake(show_public_availability=True, show_public_booker_names=True, public_token="t")
    monkeypatch.setattr(views_public, "get_public_makerspace", lambda slug: fake(timezone="UTC"))
    monkeypatch.setattr(views_public, "require_module_for_servable", lambda *a: None)
    monkeypatch.setattr(views_public, "get_object_or_404", lambda *a, **kw: space)
    monkeypatch.setattr(views_public, "_public_spaces", lambda m: None)
    monkeypatch.setattr(views_public, "PublicSpaceAvailabilityQuerySerializer", lambda data: fake(
        is_valid=lambda raise_exception: True, validated_data={"starts_at": None, "ends_at": None}))
    monkeypatch.setattr(views_public, "PublicSpaceAvailabilitySerializer", lambda payload: fake(data=payload))
    monkeypatch.setattr(views_public, "confirmed_occupancy", lambda *a: fake(only=lambda *f: [booking]))
    monkeypatch.setattr(views_public, "occupied_window", lambda *a: (None, None))
    monkeypatch.setattr(views_public, "published_open_intervals", lambda *a: [])
    monkeypatch.setattr(views_public, "public_booking_row_id", lambda pk: pk)
    monkeypatch.setattr(views_public, "minors_without_consent", lambda ids: withheld & ids)
    monkeypatch.setattr("apps.bookings.busy_overlay.public_busy_blocks", lambda *a: [])
    data = views_public.PublicSpaceAvailabilityView().get(fake(query_params={}), "slug", "t").data
    assert data["availability"][0]["booker_name"] == name


class Gifts(list):
    """Just enough of a queryset for the supporter list."""

    def filter(self, **kw):
        return self

    def exclude(self, **kw):
        return self

    def values_list(self, *fields):
        return []

    def values(self, *fields):
        return self

    def distinct(self):
        return self

    def count(self):
        return len(self)

    def select_related(self, *a):
        return self

    def order_by(self, *a):
        return self

    def iterator(self, chunk_size):
        return iter(self)


def test_campaign_supporters(monkeypatch):
    gifts = Gifts([fake(donor_id=9, donor=object(), donor_name="Kid"), fake(donor_id=4, donor=object(), donor_name="Asha")])
    monkeypatch.setattr(donation_models.Donation, "objects", gifts)
    monkeypatch.setattr(wall, "public_display_name_for_snapshot", lambda name, user: name)
    monkeypatch.setattr(wall, "minors_without_consent", lambda ids: {9})
    monkeypatch.setattr(wall, "returned_amounts", lambda space, gifts: {})  # nothing was sent back
    assert wall.supporters(fake(makerspace_id=1))["supporters"] == ["Asha"]
