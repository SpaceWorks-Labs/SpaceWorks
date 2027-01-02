"""Copying a priced room creates a price, so it needs the whole space like creating one (decision 2301)."""
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from apps.bookings import services_clone
from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, limits, refused  # noqa: F401


def admit(monkeypatch, price):
    source = NS(pk=1, makerspace=SPACE, makerspace_id=SPACE.pk, payment_amount=price)
    monkeypatch.setattr(services_clone, "_locked_space", lambda space_id: source)
    monkeypatch.setattr(services_clone.booking_authority, "require_tenant", lambda actor, makerspace: None)
    monkeypatch.setattr(services_clone, "require_feature", lambda space, feature: None)
    monkeypatch.setattr("apps.managed_hosting.extra_quotas.check_extra_quota", lambda makerspace, kind, **_more: None)
    return lambda: services_clone._admit(source.pk, ACTOR, False, None)


def test_a_unit_limited_manager_cannot_copy_a_priced_room(monkeypatch, limits):  # noqa: F811
    limits.narrow = {A.MANAGE_BOOKINGS}
    assert refused(admit(monkeypatch, Decimal("12")))


@pytest.mark.parametrize("price,narrow", [(Decimal("0"), True), (Decimal("12"), False)])
def test_a_free_room_or_a_whole_space_manager_still_copies(monkeypatch, limits, price, narrow):  # noqa: F811
    limits.narrow = {A.MANAGE_BOOKINGS} if narrow else set()
    assert admit(monkeypatch, price)()[2] is None
