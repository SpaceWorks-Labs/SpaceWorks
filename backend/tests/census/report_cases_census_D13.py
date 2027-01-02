"""Report builders that read one module switch per retained source (round 10, group 2 remainder).

Every case runs the REAL builder for a tenant that holds one retained row per source, on/off/restored through
`reader_cycle`. `call(space, key)` is evaluated fresh each phase; `expect(key, on)` is written from the builder's
documented contract (a hidden source contributes nothing), never from an observation.
"""
from dataclasses import dataclass
from typing import Callable

PREFIX = 'tests/census/test_connections_census_D13_r10_reports.py::'
OPS = 'apps/operations/'
CHAT = ('telegram', 'slack', 'mattermost', 'discord', 'webhook')


@dataclass(frozen=True)
class RCase:
    readers: tuple
    keys: tuple
    modules: tuple
    seeds: tuple
    call: Callable
    expect: Callable
    features: tuple = ()


def _fresh(space):
    space.refresh_from_db()
    return space


def seed_row(space, key, seed):
    from tests.census.usage_world_census_D13 import actor, person, seed_mobile
    from tests.return_helpers import make_issued_request, make_product
    if seed == 'loan':
        make_issued_request(space, actor(), [(make_product(space, 'Loan item'), 1)])
    elif seed == 'asset':
        from apps.inventory.models import InventoryAsset
        InventoryAsset.objects.create(makerspace=space, product=make_product(space, 'Asset item'),
                                      asset_tag='d13-r10', status='available')
    elif seed == 'qr':
        from apps.boxes.models import QrCode
        QrCode.objects.create(makerspace=space, target_type='asset', target_id=1)
    elif seed == 'delivery':
        from uuid import uuid4
        from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
        envelope = NotificationEnvelope.objects.create(
            makerspace=space, recipient=person('d13-r10-recipient'), feature='hardware_requests', event='accepted',
            audience='member', source_kind='hardware_requests.lifecycle', source_id='1', dedup_key=uuid4().hex,
            message_body='Your request was accepted')
        NotificationDelivery.objects.create(makerspace=space, envelope=envelope, channel=key, target_key=uuid4().hex,
                                            provider='d13', provider_source='own', state='sent')
    elif seed == 'log':
        from apps.integrations.models_notifications import NotificationDeliveryLog
        NotificationDeliveryLog.objects.create(makerspace=space, channel=key, feature='hardware_requests',
                                               event='created', text_body='d13', status='sent')
    elif seed == 'audit_login':
        from apps.audit.services import record
        record(actor(), 'auth.device_login_succeeded', makerspace=space,
               meta={'platform': 'apple', 'environment': 'production'})
    elif seed == 'mobile_usage':
        from datetime import date
        from apps.accounts.models_activity import ChannelUsageDay
        seed_mobile(space)
        ChannelUsageDay.objects.create(makerspace=space, channel='ios', area='accounts', day=date.today(), count=3)
    else:
        raise AssertionError(seed)


def _summary(space, key):
    from apps.operations.reports_ab_stock import build_summary
    summary = build_summary(_fresh(space).pk)
    return summary['active_loans'] if key == 'request_workflow' else summary['assets']


def _utilisation(space, key):
    from apps.operations.reports_ab_stock import build_inventory_utilisation
    return sum(r['row_kind'] == 'asset' for r in build_inventory_utilisation(_fresh(space).pk).records)


def _control(space, key):
    from apps.operations.reports_inventory_control import build_inventory_control
    return any(r['module_key'] == key for r in build_inventory_control(_fresh(space).pk).records)


def _health(space, key):
    from apps.operations.reports_j_health import build_module_operational_health
    return any(r['module_key'] == key and r.get('delivery_kind') == 'notification_delivery'
               for r in build_module_operational_health(_fresh(space).pk).records)


def _communications(space, key):
    from apps.operations.reports_communications import build_communications_health
    return sum(r['delivery_count'] for r in build_communications_health(_fresh(space).pk).records
               if r['channel'] == key)


def _ledger(space, key):
    from apps.operations.reports_communications_ledgers import ledger_rows
    return sum(r['delivery_count'] for r in ledger_rows(_fresh(space), 'day', None) if r['channel'] == key)


def _mobile_auth(space, key):
    from apps.operations.reports_mobile_auth import build_mobile_auth
    return len(build_mobile_auth(_fresh(space).pk).records) > 0


def _usage(space, key):
    from apps.operations.reports_channel_usage import collect
    out = collect([_fresh(space)], include_null=True, date_range=None, grain='day')
    return (any(k[2] == 'session_days' and k[3] == 'android' for k in out),
            any(k[2] == 'api_calls' and k[3] == 'ios' for k in out),
            any(k[2] == 'new_accounts' and k[3] == 'android' for k in out))


def _truthy(key, on):
    return on


def _count(key, on):
    return 1 if on else 0


def _asset_loan(key, on):
    return 1 if on else 0


def _triple(key, on):
    return (on, on, on)


CASES = {
    'ab_summary': RCase(((OPS + 'reports_ab_stock.py', 'build_summary'),), ('request_workflow', 'asset_units'),
                        ('public_inventory', 'request_workflow', 'asset_units'), ('loan', 'asset'), _summary,
                        _asset_loan),
    'ab_utilisation': RCase(((OPS + 'reports_ab_stock.py', 'build_inventory_utilisation'),),
                            ('request_workflow', 'asset_units'),
                            ('public_inventory', 'request_workflow', 'asset_units'), ('asset',), _utilisation,
                            _asset_loan),
    'inventory_control': RCase(((OPS + 'reports_inventory_control.py', 'build_inventory_control'),),
                               ('public_inventory', 'qr_management', 'asset_units'),
                               ('public_inventory', 'qr_management', 'asset_units'), ('asset', 'qr'), _control,
                               _truthy),
    'j_health': RCase(((OPS + 'reports_j_health.py', 'build_module_operational_health'),), ('sms', 'whatsapp'),
                      ('notifications',), ('delivery',), _health, _truthy),
    'communications': RCase(((OPS + 'reports_communications.py', 'build_communications_health'),), CHAT,
                            ('notifications',), ('delivery',), _communications, _count),
    'ledger': RCase(((OPS + 'reports_communications_ledgers.py', 'ledger_rows'),), CHAT, ('notifications',),
                    ('log',), _ledger, _count),
    'mobile_auth': RCase(((OPS + 'reports_mobile_auth.py', 'build_mobile_auth'),), ('mobile',), ('mobile',),
                         ('audit_login',), _mobile_auth, _truthy),
    'channel_usage': RCase(((OPS + 'reports_channel_usage.py', 'collect'),
                            (OPS + 'reports_channel_usage.py', '_first_days')), ('mobile',), ('mobile',),
                           ('mobile_usage',), _usage, _triple),
}


def case_keys():
    return tuple((name, key) for name, case in CASES.items() for key in case.keys)


# `request_workflow` and `public_inventory` share the Inventory master (loans.enabled), so turning them off also turns
# off the gate that decides whether the builder reaches the read. These keys are proven by a dedicated test: the
# read runs and answers while on, and is decided (never reached) while the master is off.
MASTER_GATED = {('ab_summary', 'request_workflow'), ('ab_utilisation', 'request_workflow'),
                ('handover_home', 'request_workflow')}
GATED = PREFIX + 'test_master_gated_key_is_decided_before_its_own_read'
CYCLE = PREFIX + 'test_report_builder_reads_its_switch_both_ways'


def proofs_for(cases):
    return {(*reader, key): GATED if (name, key) in MASTER_GATED else CYCLE
            for name, case in cases.items() for reader in case.readers for key in case.keys}


def report_proofs():
    return proofs_for(CASES)
