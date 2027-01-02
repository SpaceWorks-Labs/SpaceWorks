"""`own_membership` reads `member_accounts` behind the `membership` guard of the helper it calls.

The installer keeps the two switches together (membership requires member accounts), so the reader's own line is
reached alone only by a stored state that lost the accounts switch and kept membership."""
import pytest

from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.self_service_access import own_membership
from tests.census.links_census_D13 import gate_sites
from tests.census.r18_support_census_D13 import seed_member
from tests.census.r15_support_census_D13 import gated
from tests.census.read_sites_census_D13 import observed
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
READER = ('apps/makerspaces/self_service_access.py', 'own_membership')


def test_own_membership_needs_member_accounts_even_where_membership_stayed_on():
    space = world('d13-own-membership', {'membership'}, features={'membership.self_service'})
    seed_member(space)
    user = space._d13_member.user
    stored = list(space.enabled_modules)
    rows = list(MakerspaceMembership.objects.filter(user=user).values())
    lines = {(path, line, 'member_accounts') for (_, key), sites in gate_sites().items() if key == 'member_accounts'
             for path, function, line in sites if (path, function) == READER}
    assert lines
    without = [key for key in stored if key != 'member_accounts']
    for modules, expected in ((stored, 'reached'), (without, 'refused'), (stored, 'reached')):
        Makerspace.objects.filter(pk=space.pk).update(enabled_modules=modules)
        answer, executed = observed(lambda: gated(lambda: own_membership(user, space.pk), 'member_accounts'))
        assert answer == expected
        assert lines <= executed.switches
        assert list(MakerspaceMembership.objects.filter(user=user).values()) == rows
