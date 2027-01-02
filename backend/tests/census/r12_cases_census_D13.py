"""Round 12: the last report-builder readers (mobile push, consumption sources, loan throughput) plus the ledger and
QR-batch views, each run for real over retained rows on/off/restored through `reader_cycle`. Django is imported lazily."""
from tests.census.report_cases_census_D13 import OPS, RCase, _fresh

PREFIX = 'tests/census/test_connections_census_D13_r12_readers.py::'
CYCLE = PREFIX + 'test_builder_reads_its_switch_both_ways'
VIEWS = PREFIX + 'test_view_is_served_on_and_refused_off'
VIEW_PATH = 'apps/operations/'


def seed_r12(space, seed):
    from tests.census.usage_world_census_D13 import actor, machine, person
    if seed == 'push_attempt':
        from apps.integrations.models import NotificationDeliveryLog, PushDevice
        from apps.integrations.models_tracking import PushDeliveryAttempt
        from tests.accounts.account_factories import device_grant
        user = person('d13-r12-push')
        device = PushDevice.objects.create(makerspace=space, user=user,
                                           device_grant=device_grant(user, platform='apple'), provider='apns',
                                           environment='development', token_ciphertext='private',
                                           token_fingerprint='d' * 64)
        log = NotificationDeliveryLog.objects.create(makerspace=space, channel='native_push',
                                                     feature='hardware_requests', event='accepted', status='sent')
        PushDeliveryAttempt.objects.create(delivery_log=log, push_device=device, platform='apple', status='sent')
    elif seed == 'pooled_service':
        from apps.machines.models import MachineConsumablePool
        from tests.analytics.ab_service_helpers import service
        target = machine(space)[1]
        pool = MachineConsumablePool.objects.create(makerspace=space, machine=target, material='PLA', unit='grams',
                                                    initial_grams=1000, remaining_grams=500, low_threshold_grams=600)
        service(space, target, pool, actor(), quantity=20)
    elif seed == 'direct_loan':
        from tests.accounts.deletion_factories import loan
        loan(person('d13-r12-borrower'), space)
    elif seed == 'product_asset':
        from apps.inventory.models import InventoryAsset
        from tests.return_helpers import make_product
        from apps.inventory.models import TrackingMode
        product = make_product(space, 'Generate item')
        # Decision 1091: units belong to an individual-tracked product; generating them on a quantity-tracked one is 409 `convert_first`.
        product.tracking_mode = TrackingMode.INDIVIDUAL
        product.save(update_fields=['tracking_mode'])
        InventoryAsset.objects.create(makerspace=space, product=product, asset_tag='d13-r12', status='available')
    else:
        raise AssertionError(seed)


def _mobile(space, key):
    from apps.operations.reports_communications import build_communications_health
    return sum(r['delivery_count'] for r in build_communications_health(_fresh(space).pk).records
               if r['channel'] == 'native_push')


def _consumption(space, key):
    from apps.operations.reports_ab_consumables import consumption_sources
    return sorted({row[1] for row in consumption_sources(_fresh(space), None)
                   if row[1] in ('pooled_service', 'reservation', 'non_pool_consumption')})


def _consumption_expect(key, on):
    return ['pooled_service'] if on else []


def _throughput(space, key):
    from apps.operations.reports_workflow import build_loan_throughput
    return sorted({r['source'] for r in build_loan_throughput(_fresh(space).pk).records})


def _throughput_expect(key, on):
    return ['public_self_checkout'] if on else ['request_workflow']


def _count(key, on):
    return 1 if on else 0


CASES = {
    'communications_mobile': RCase(((OPS + 'reports_communications.py', 'build_communications_health'),),
                                   ('mobile',), ('mobile', 'notifications'), ('push_attempt',), _mobile, _count),
    'consumption_sources': RCase(((OPS + 'reports_ab_consumables.py', 'consumption_sources'),),
                                 ('machine_service',), ('machines', 'machine_service'), ('pooled_service',),
                                 _consumption, _consumption_expect),
    'loan_throughput': RCase(((OPS + 'reports_workflow.py', 'build_loan_throughput'),), ('guest_handover',),
                             ('guest_handover',), ('direct_loan',), _throughput, _throughput_expect),
}


def case_keys():
    return tuple((name, key) for name, case in CASES.items() for key in case.keys)


# Views: each reader is driven through its own request (see the test) so its own line and switch operand execute.
LEDGER = VIEW_PATH + 'views_ledger.py'
QR = VIEW_PATH + 'views_qr_batches.py'
VIEW_CASES = {
    'ledger': dict(readers=((LEDGER, 'LedgerView.get'), (LEDGER, 'LedgerExportView.get'),
                            (LEDGER, '_aggregate_ledger_makerspace_id')),
                   key='public_inventory', modules=('public_inventory',), seed=None),
    'qr_generate': dict(readers=((QR, 'AssetGenerateView.post'),), key='asset_units',
                        modules=('public_inventory', 'asset_units'), seed='product_asset'),
    'qr_asset': dict(readers=((QR, 'AssetQrView.post'),), key='asset_units',
                     modules=('public_inventory', 'asset_units'), seed='product_asset'),
}


def r12_proofs():
    proofs = {(*reader, key): CYCLE for case in CASES.values() for reader in case.readers for key in case.keys}
    proofs.update({(*reader, case['key']): VIEWS for case in VIEW_CASES.values() for reader in case['readers']})
    return proofs
