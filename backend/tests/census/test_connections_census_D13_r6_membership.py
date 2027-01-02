"""Round 6, held cell 152: membership module and membership.public_plans read by the public offer builder."""
import pytest
from django.db import connection

from apps.inventory.public_offers import build_public_offers
from apps.makerspaces.models import MembershipPlan
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_membership, pytest.mark.area_inventory]
READER = ('apps/inventory/public_offers.py', 'build_public_offers')


@pytest.mark.parametrize('upstream', ['membership', 'feature:membership.public_plans'])
def test_public_offers_list_memberships_only_while_the_module_and_capability_are_on(upstream):
    assert connection.get_autocommit()
    space = world('d13-r6-public-offers', {'membership'}, features={'membership.public_plans'})
    space.public_site_enabled = True
    space.save(update_fields=['public_site_enabled'])
    plan = MembershipPlan.objects.create(makerspace=space, name='D13 public plan', interval='monthly',
                                         is_public=True, is_active=True)
    baseline = {}

    def read():
        space.refresh_from_db()
        offers, _next_events = build_public_offers([space])
        keys = offers[space.pk]
        # Every offer other than memberships is independent of this switch: it must not move.
        others = tuple(key for key in keys if key != 'memberships')
        assert baseline.setdefault('others', others) == others
        return 'memberships' in keys

    reader_cycle(space, upstream, read, expected_on=True, expected_off=False, readers={READER},
                 retained=(MembershipPlan.objects.filter(pk=plan.pk),))
