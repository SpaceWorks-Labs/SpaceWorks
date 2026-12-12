"""Round 12: the remaining report builders and the ledger / QR-batch views read their switch over retained rows."""
import re

import pytest
from django.db import connection

from tests.census.r12_cases_census_D13 import CASES, VIEW_CASES, case_keys, seed_r12
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import upstream_switch, world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]


def _slug(*parts):
    return re.sub(r'[^a-z0-9]+', '-', 'd13-r12-' + '-'.join(parts))[:50]


@pytest.mark.parametrize('name,key', case_keys())
def test_builder_reads_its_switch_both_ways(name, key):
    assert connection.get_autocommit()
    case = CASES[name]
    space = world(_slug(name, key), set(case.modules) | {key})
    for seed in case.seeds:
        seed_r12(space, seed)
    on = case.expect(key, True)
    off = on if upstream_switch(key)[0] == 'none' else case.expect(key, False)
    reader_cycle(space, key, lambda: case.call(space, key), expected_on=on, expected_off=off,
                 readers=set(case.readers))


def _request(space, name):
    from django.urls import reverse
    client = space._d13_settings_client
    header = {'HTTP_X_MAKERSPACE_ID': str(space.pk)}
    if name == 'ledger':
        return client.get(reverse('ledger', args=[space.pk]), **header)
    if name == 'ledger_export':
        return client.get(reverse('ledger-export', args=[space.pk]), **header)
    if name == 'ledger_aggregate':
        return client.get(reverse('ledger-aggregate'), {'makerspace': space.pk}, **header)
    from apps.inventory.models import InventoryAsset, InventoryProduct
    if name == 'qr_generate':
        product = InventoryProduct.objects.get(makerspace=space)
        return client.post(reverse('asset-generate', args=[product.pk]), {'count': 1}, format='json', **header)
    asset = InventoryAsset.objects.get(makerspace=space)
    return client.post(reverse('asset-qr', args=[asset.pk]), **header)


VIEW_REQUESTS = (('ledger', 'ledger', 'LedgerView.get'), ('ledger', 'ledger_export', 'LedgerExportView.get'),
                 ('ledger', 'ledger_aggregate', '_aggregate_ledger_makerspace_id'),
                 ('qr_generate', 'qr_generate', 'AssetGenerateView.post'), ('qr_asset', 'qr_asset', 'AssetQrView.post'))


@pytest.mark.parametrize('case_name,request_name,function', VIEW_REQUESTS)
def test_view_is_served_on_and_refused_off(case_name, request_name, function):
    assert connection.get_autocommit()
    case = VIEW_CASES[case_name]
    space = world(_slug(request_name), set(case['modules']))
    if case['seed']:
        seed_r12(space, case['seed'])

    def call():
        response = _request(space, request_name)
        if response.status_code < 300:
            return 'served'
        assert response.status_code in (400, 403, 404), (request_name, response.status_code)
        return 'refused'
    readers = {reader for reader in case['readers'] if reader[1] == function}
    reader_cycle(space, case['key'], call, expected_on='served', expected_off='refused', readers=readers)
