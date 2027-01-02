"""Round 6, held cell 33: ownerless inventory.consumables / inventory.self_checkout readers at real staff routes."""
import pytest
from django.db import connection
from django.urls import reverse

from apps.inventory.models import InventoryProduct
from apps.makerspaces.platform import feature_enabled
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.return_helpers import make_member, make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory, pytest.mark.area_lending,
              pytest.mark.area_guest_handover]
FEATURE_OFF = (404, 'feature_disabled')
# file, reader, upstream, URL name: the real routes whose handler reads the ownerless capability.
ROUTES = (
    ('apps/inventory/views_consumables.py', '_space', 'feature:inventory.consumables', 'admin-consumables'),
    ('apps/hardware_requests/direct_loan_views.py', 'DirectLoanListCreateView.post',
     'feature:inventory.self_checkout', 'hardware_requests:direct-loans'),
    ('apps/hardware_requests/direct_loan_views.py', 'DirectLoanMemberListView.get_queryset',
     'feature:inventory.self_checkout', 'hardware_requests:direct-loan-members'),
)


@pytest.mark.parametrize('path,function,upstream,name', ROUTES, ids=[f'{f}>{u}' for _, f, u, _ in ROUTES])
def test_ownerless_capability_route_reads_its_switch_both_ways(path, function, upstream, name):
    assert connection.get_autocommit(), 'Commit before the client takes its own gate connection (613)'
    key = upstream.removeprefix('feature:')
    space = world('d13-r6-ownerless-route', {'machines'}, features={key})
    member = make_member('d13-r6-borrower', space, membership_role='member', role='requester')
    product = make_product(space, name='D13 retained supply', is_consumable=True)
    kwargs = {'makerspace_id': space.pk}
    url = reverse(name, kwargs=kwargs)

    def call():
        response = space._d13_settings_client.get(url)
        if name.endswith('direct-loans'):
            # Off keeps the return queue only when there is a loan to return.
            space.refresh_from_db()
            if feature_enabled(space, key):
                assert (response.status_code, response.data.get('code')) == (200, None), response.data
                assert response.data['count'] == 0 and response.data['results'] == []
            else:
                assert (response.status_code, response.data.get('code'), response.data.get('feature')) == (*FEATURE_OFF, key)
            issue = space._d13_settings_client.post(url, {}, format='json')
            if issue.status_code == 400:
                assert {field: [detail.code for detail in errors] for field, errors in issue.data.items()} == {
                    'borrower_id': ['required'], 'evidence_id': ['required'],
                }
            return (issue.status_code, issue.data.get('code'), ())
        if response.status_code != 200:
            return (response.status_code, str(response.data['code']), ())
        if name == 'admin-consumables':
            assert response.data['count'] == 1
            return (200, None, tuple((row['id'], row['name'], row['remaining']) for row in response.data['results']))
        assert response.data['count'] == 1  # exactly the one active member seeded above
        return (200, None, (1,))

    on = {'admin-consumables': (200, None, ((product.pk, 'D13 retained supply', '10'),)),
          'hardware_requests:direct-loans': (400, None, ()),
          'hardware_requests:direct-loan-members': (200, None, (1,))}[name]
    off = (404, 'capability_disabled' if name == 'admin-consumables' else 'feature_disabled', ())
    reader_cycle(space, upstream, call, expected_on=on, expected_off=off, readers={(path, function)},
                 retained=(InventoryProduct.objects.filter(pk=product.pk),))
    assert member.pk
