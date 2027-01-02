"""Read sites at real staff HTTP routes; exact seeded identities and restoration."""
import pytest
from django.db import connection
from django.urls import reverse
from django.utils.text import slugify

from apps.inventory.categories import DEFAULT_CATEGORIES
from apps.inventory.models import Category, InventoryAsset
from apps.makerspaces.models import MembershipPlan
from tests.return_helpers import make_product
from tests.census.route_readers_census_D13 import ROUTE_READERS
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_staff_admin,
              pytest.mark.area_inventory, pytest.mark.area_membership]


@pytest.mark.parametrize('file,function,upstream,url_name,subject,shape', ROUTE_READERS,
                         ids=[f + ':' + reader + '>' + key for f, reader, key, *_ in ROUTE_READERS])
def test_generated_staff_read_route(file, function, upstream, url_name, subject, shape):
    assert connection.get_autocommit(), 'Commit before a client can acquire another gate connection (613)'
    space = world('d13-staff-read-route', {'asset_units', 'membership'})
    defaults = [Category.objects.get(makerspace=space, slug=slugify(name)) for name in DEFAULT_CATEGORIES]
    assert [(row.name, row.display_order) for row in defaults] == [
        (name, order) for order, name in enumerate(DEFAULT_CATEGORIES)]
    category = Category.objects.create(makerspace=space, name='D13 meters', slug='d13-meters')
    product = make_product(space, name='D13 meter', category=category, tracking_mode='individual',
                           total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag='D13-meter-1')
    plan = MembershipPlan.objects.create(makerspace=space, name='D13 monthly', interval='monthly')
    subjects = {'space': space, 'product': product, 'category': category, 'asset': asset, 'plan': plan}
    kind = shape.removeprefix('paged_').removeprefix('list_')
    identity = subjects[kind].pk
    identities = (identity,)
    if shape == 'paged_category':
        identities = tuple(row.pk for row in sorted([*defaults, category], key=lambda row: (row.display_order, row.name)))
    expected_on = (200, None, identities)

    def call():
        response = space._d13_settings_client.get(reverse(url_name, args=[subjects[subject].pk]))
        if response.status_code != 200:
            return (response.status_code, str(response.data['code']), ())
        if shape.startswith('paged_'):
            assert response.data['count'] == len(identities)
            rows = response.data['results']
        elif shape.startswith('list_'):
            rows = response.data
        else:
            rows = [response.data]
        return (response.status_code, None, tuple(row['id'] for row in rows))

    reader_cycle(space, upstream, call, expected_on=expected_on, expected_off=(404, 'module_disabled', ()),
                 readers={('apps/admin_api/' + file + '.py', function)},
                 retained=(Category.objects.filter(pk=category.pk), type(product).objects.filter(pk=product.pk),
                           InventoryAsset.objects.filter(pk=asset.pk), MembershipPlan.objects.filter(pk=plan.pk)))
