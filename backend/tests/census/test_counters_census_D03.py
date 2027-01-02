"""Deterministic two-session regressions for two source-confirmed lost updates."""
from threading import Barrier

import pytest
from django.db import connection

from apps.audit.models import AuditLog
from apps.card_designs import staff_card_services
from apps.card_designs.models_staff_cards import StaffCard
from apps.encryption.models import PiiMakerspaceWriteFence
from apps.makerspaces import member_card_services
from apps.makerspaces.models import MakerspaceMembership, MemberCard
from tests.account_split.sweep_helpers import make_role_account
from tests.census.races_census_D03 import race
from tests.return_helpers import make_member, make_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_membership]


@pytest.mark.parametrize("kind", [
    pytest.param("staff"),
    pytest.param("member"),
])
def test_each_concurrent_print_keeps_its_counter_increment_and_audit(kind):
    if connection.vendor != "postgresql":
        pytest.fail("D03 lost-update regressions require PostgreSQL.")
    space = make_space(f"d03-print-{kind}")
    actor = make_member(f"d03-print-{kind}", space)
    PiiMakerspaceWriteFence.objects.get_or_create(makerspace_id=space.pk)
    model = StaffCard if kind == "staff" else MemberCard
    if kind == "staff":
        membership = MakerspaceMembership.staff_tracks.get(makerspace=space, user=actor)
    else:
        holder = make_role_account(space, role_slug="member", username="d03-card-holder")
        membership = MakerspaceMembership.objects.get(makerspace=space, user=holder)
    card = model.objects.create(makerspace=space, membership=membership, card_number=1)
    snapshots_loaded = Barrier(2)

    def print_card(_):
        # Both callers read 0 before either command writes. A correct service
        # must reload under its own row lock, or increment in the database.
        snapshot = model.objects.get(pk=card.pk)
        snapshots_loaded.wait(timeout=10)
        if kind == "staff":
            staff_card_services.record_print(actor, snapshot)
        else:
            member_card_services.record_print(actor, [snapshot])
        return "printed"

    before = AuditLog.objects.filter(makerspace=space).count()
    assert race(print_card) == ["printed", "printed"]
    action = f"{kind}_card.printed"
    assert AuditLog.objects.filter(makerspace=space).count() == before + 2
    assert AuditLog.objects.filter(makerspace=space, action=action).count() == 2
    card.refresh_from_db()
    assert card.print_count == 2
    assert sorted(AuditLog.objects.filter(makerspace=space, action=action).values_list(
        "meta__count", flat=True)) == [1, 2]
