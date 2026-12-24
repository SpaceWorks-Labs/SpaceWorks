"""A space with more than 200 staff still tells its Shop Manager (backend-B23 r2 F8)."""

import pytest

from apps.accounts.models import User
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
from apps.shop.notices import STOCK_SOURCE, shop_staff, staff_notice

from .helpers import product, shop_manager, shop_space

pytestmark = pytest.mark.django_db


def test_a_shop_manager_behind_many_other_staff_is_still_told():
    space = shop_space("crowded-shop")
    role = MakerspaceRole.objects.create(makerspace=space, name="Helper", slug="helper", granted_actions=["view_inventory"])
    people = User.objects.bulk_create(User(username=f"crowd-{n}") for n in range(205))
    MakerspaceMembership.staff_tracks.bulk_create(MakerspaceMembership(
        user=person, makerspace=space, track=MakerspaceMembership.Track.STAFF,
        assigned_role=role, role="custom", status="active") for person in people)
    manager = shop_manager(space)
    muted = shop_manager(space, "crowd-muted")
    MakerspaceMembership.staff_tracks.filter(user=muted, makerspace=space).update(receives_notifications=False)

    assert shop_staff(space) == [manager]
    _row, variant = product(space, manager, price="10.00", stock=1)
    assert staff_notice(space, variant, "shop_low_stock", crossing="fell")
    envelope = NotificationEnvelope.objects.get(source_id=str(variant.pk), source_kind=STOCK_SOURCE)
    assert envelope.recipient_id == manager.pk
