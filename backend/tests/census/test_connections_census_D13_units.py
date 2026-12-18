"""Membership wrappers and registry-driven unit reads at the downstream function."""
from types import SimpleNamespace

import pytest
from apps.accounts.models import User
from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit
from apps.makerspaces.member_units import UnitError
from tests.accounts.account_factories import make_membership
from tests.return_helpers import make_user
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_payments_ledger]


def unit_world():
    space = world("d13-unit-readers", {"membership"}, features={"membership.units"})
    user = make_user("d13-unit-member")
    membership = make_membership(user, space)
    unit = MemberUnit.objects.create(makerspace=space, name="Kochi", slug="kochi", code="KOC",
                                     path="/KOC/", payment_instructions="Pay the Kochi treasurer")
    MembershipUnit.objects.create(makerspace=space, membership=membership, unit=unit)
    return space, user, membership, unit


@pytest.mark.parametrize("upstream", ["membership", "feature:membership.units"])
def test_card_unit_chain_reads_the_live_membership_switch(upstream):
    from apps.card_designs.unit_chain import codes
    space, _, membership, unit = unit_world()

    def read():
        membership.refresh_from_db()
        return codes(membership)

    reader_cycle(space, upstream, read, expected_on=("KOC",), expected_off=(),
        readers={("apps/card_designs/unit_chain.py", "chain")},
        retained=(MemberUnit.objects.filter(pk=unit.pk), MembershipUnit.objects.filter(membership=membership)))


def test_payment_instructions_read_the_live_units_feature():
    from apps.payments.unit_instructions import resolve_unit_instructions
    space, user, membership, unit = unit_world()
    row = SimpleNamespace(pk=117, member_id=user.pk, makerspace_id=space.pk)
    expected = {117: {"text": "Pay the Kochi treasurer", "unit": {"id": unit.pk, "name": "Kochi", "code": "KOC"}}}
    reader_cycle(space, "feature:membership.units", lambda: resolve_unit_instructions([row], user),
        expected_on=expected, expected_off={},
        readers={("apps/payments/unit_instructions.py", "resolve_unit_instructions")},
        retained=(MemberUnit.objects.filter(pk=unit.pk), MembershipUnit.objects.filter(membership=membership)))
    assert resolve_unit_instructions([row], make_user("d13-other-payer")) == {}


@pytest.mark.parametrize("upstream", ["membership", "feature:membership.units"])
def test_import_unit_resolution_reads_the_live_membership_switch(upstream):
    from apps.admin_api.bulk_import_members_units import resolve_import_unit
    space, _, membership, unit = unit_world()
    actor = User.objects.get(username="d13-settings-root")

    def read():
        space.refresh_from_db()
        try:
            return (200, None, resolve_import_unit(actor, space, unit.pk, False).pk)
        except UnitError as exc:
            return (exc.status_code, str(exc.detail["code"]), None)

    reader_cycle(space, upstream, read, expected_on=(200, None, unit.pk),
        expected_off=(400, "member_units_off", None),
        readers={("apps/admin_api/bulk_import_members_units.py", "resolve_import_unit")},
        retained=(MemberUnit.objects.filter(pk=unit.pk), MembershipUnit.objects.filter(membership=membership)))
