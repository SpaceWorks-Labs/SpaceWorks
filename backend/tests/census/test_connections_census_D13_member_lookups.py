"""Real scoped staff-space/member lookups; feature-off never drops the member."""
import pytest
from django.db import connection
from rest_framework.exceptions import APIException

from apps.makerspaces.models import MakerspaceMembership
from tests.census.round4_readers_census_D13 import MEMBER_READERS, family_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.return_helpers import make_member, make_print_manager, make_user

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_membership]
CASES = family_cases(MEMBER_READERS, features=True) + family_cases(MEMBER_READERS, features=False)


@pytest.mark.parametrize('path,function,upstream', CASES,
                         ids=[f + '>' + key for _, f, key in CASES])
def test_scoped_membership_lookup_reads_its_feature(path, function, upstream):
    from apps.admin_api import views_membership_l4_common as lookups
    assert connection.get_autocommit() and not connection.in_atomic_block
    feature = upstream.startswith('feature:')
    key = upstream.removeprefix('feature:') if feature else 'membership.units'
    space = world('d13-member-lookups', {'membership'}, features={key})
    actor = make_member('d13-member-lookup-manager', space)
    person = make_user('d13-member-lookup-person')
    from tests.accounts.account_factories import make_membership
    member = make_membership(person, space)

    denied_actor = make_print_manager('d13-member-lookup-denied', space)  # staff standing, no membership MANAGE action

    def call():
        try:
            result = getattr(lookups, function)(actor,
                space.pk if function == 'staff_space' else member.pk, key.removeprefix('membership.'))
            allowed = ('allowed', result.pk)
        except APIException as exc:
            allowed = (exc.status_code, str(exc.detail['code']), str(exc.detail['feature' if feature else 'module']))
        if function != 'staff_membership':
            return allowed
        # Hidden row (593(1), 673): staff without the action are refused 403 only AFTER the route's feature gate, so the
        # gate line inside `_refuse_hidden`'s callback reads the switch: typed 404 off, plain 403 on.
        try:
            lookups.staff_membership(denied_actor, member.pk, key.removeprefix('membership.'))
            denied = ('allowed',)
        except APIException as exc:
            detail = exc.detail
            denied = (exc.status_code, str(detail['code']), str(detail['feature' if feature else 'module']))                 if isinstance(detail, dict) else (exc.status_code, str(getattr(detail, 'code', detail)))
        return allowed, denied

    on = ('allowed', space.pk if function == 'staff_space' else member.pk)
    off = (404, 'feature_disabled', key) if feature else (404, 'module_disabled', 'membership')
    reader_cycle(space, upstream, call,
                 expected_on=(on, (403, 'permission_denied')) if function == 'staff_membership' else on,
                 expected_off=(off, off) if function == 'staff_membership' else off,
                 readers={(path, function)},
                 retained=(MakerspaceMembership.objects.filter(pk=member.pk),))
