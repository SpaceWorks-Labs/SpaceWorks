"""Round 19 (`r23`): direct-reader cases for readers whose switch line returns an empty answer when off.

Same contract as rounds 15-18: the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle` and
`expect` is the reader's documented contract. Every case observes SQL (`queried`): the on phase reaches the table the switch
guards, the off phase returns before touching it. Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import APPS, actor, fresh, made_event, ns, queried, space_case, truthy, value_case
from tests.census.r15_support_census_D13 import expected_answer


def _presence_items(space, key):
    from django.utils import timezone
    from apps.operations.dashboard_attention_wiring import presence_items
    from apps.presence.models import PresenceSession
    return queried(lambda: presence_items(actor(), fresh(space), timezone.now()), PresenceSession._meta.db_table)


def _supervised_items(space, key):
    from django.utils import timezone
    from apps.machines.models import SupervisedSession
    from apps.operations.dashboard_attention_wiring import supervised_items
    return queried(lambda: supervised_items(actor(), fresh(space), timezone.now()), SupervisedSession._meta.db_table)


def _warranty_sweep(space, key):
    """'reached' when the sweep asks to notify a warranty of THIS key's host (machine / asset) for this space."""
    from unittest import mock
    from apps.operations.notice_wiring_sweeps import run_warranty_notices
    asked = []
    with mock.patch('apps.operations.notice_wiring.notify_warranty_expiring', side_effect=asked.append):
        try:
            run_warranty_notices()
        except Exception as exc:  # noqa: BLE001 - only the notification requests matter
            expected_answer(exc)
    host = 'machine' if key == 'feature:machines.warranty' else 'asset'
    return 'reached' if any(row.makerspace_id == space.pk and (row.machine_id if host == 'machine' else row.asset_id)
                            for row in asked) else 'refused'


def _warranty_row(space, host):
    """A warranty expiring in five days: inside the sweep's 30-day window whatever the space's local date is."""
    from datetime import date, timedelta
    from apps.warranty.models import Warranty
    if host in {'machine', 'both'}:
        from tests.census.usage_world_census_D13 import machine
        Warranty.objects.create(makerspace=space, machine=machine(space)[1], warranty_expires_on=date.today() + timedelta(days=5))
    if host in {'asset', 'both'}:
        from apps.inventory.models import InventoryAsset
        from tests.return_helpers import make_product
        asset = InventoryAsset.objects.create(makerspace=space, product=make_product(space, 'Sweep item'),
                                              asset_tag='d13-r23', status='available')
        Warranty.objects.create(makerspace=space, asset=asset, warranty_expires_on=date.today() + timedelta(days=5))


HUB = APPS + 'operations/requests_hub/'


def _hub_flag(module, name, with_actor=False):
    """A hub availability predicate: its plain boolean answer (on: every operand true; off: the toggled one false)."""
    def call(space, key):
        from importlib import import_module
        reader = getattr(import_module('apps.operations.requests_hub.' + module), name)
        return bool(reader(actor(), fresh(space)) if with_actor else reader(fresh(space)))
    return call


def _live_roles(space, key):
    """Roles the programme hub lists for this space; the toggled switch owns exactly the roles asserted here."""
    from apps.operations.requests_hub.sources_programme import _live_roles as live
    roles = live(fresh(space))
    owned = {'feature:events.volunteering': ('volunteer',), 'feature:events.mentoring': ('mentor',),
             'feature:events.hackathons': ('co_organizer', 'judge', 'sponsor_rep')}[key]
    return all(role in roles for role in owned)


def _price_drop(space, key):
    """`on_price_change` only asks its `find()` for affected items while the switch is on."""
    from apps.payments.price_drop.hook import on_price_change
    asked = []
    try:
        on_price_change(actor(), fresh(space), 'machines', target=fresh(space), find=lambda: asked.append(1) or [])
    except Exception as exc:  # noqa: BLE001 - past the switch only the call to `find` matters
        expected_answer(exc)
    return bool(asked)


def _reminder_source(space, key):
    from apps.operations.reminder_sweeper import _source_enabled
    source = ns(module='events', requires_notifications=False, feature='inventory.maintenance_reminders')
    return bool(_source_enabled(fresh(space), source))


CASES = {
    'r23_presence_items': space_case(APPS + 'operations/dashboard_attention_wiring.py', 'presence_items', ('presence',),
                                     _presence_items),
    'r23_supervised_items': space_case(APPS + 'operations/dashboard_attention_wiring.py', 'supervised_items',
                                       ('machines',), _supervised_items, features=('machines.supervised_sessions',)),
    'r23_warranty_machines': space_case(APPS + 'operations/notice_wiring_sweeps.py', 'run_warranty_notices',
                                        ('feature:machines.warranty',), _warranty_sweep, modules=('machines',),
                                        features=('inventory.warranty',), seed=lambda space: _warranty_row(space, 'both')),
    'r23_warranty_assets': space_case(APPS + 'operations/notice_wiring_sweeps.py', 'run_warranty_notices',
                                      ('feature:inventory.warranty',), _warranty_sweep,
                                      modules=('machines',), features=('machines.warranty',),
                                      seed=lambda space: _warranty_row(space, 'both')),
    'r24_loans_on': value_case(HUB + 'sources_lending.py', '_loans_on', ('feature:loans.enabled',),
                               _hub_flag('sources_lending', '_loans_on'), modules=('request_workflow',),
                               features=('loans.enabled',)),
    'r24_jobs_on': value_case(HUB + 'sources_work.py', '_jobs_on', ('machine_service', 'machines'),
                              _hub_flag('sources_work', '_jobs_on'), modules=('machines', 'machine_service')),
    'r24_reimbursements_on': value_case(HUB + 'sources_events.py', '_reimbursements_on', ('event_reimbursements', 'events'),
                                        _hub_flag('sources_events', '_reimbursements_on', True),
                                        modules=('events', 'event_reimbursements'), seed=made_event),
    'r24_claims_available': value_case(HUB + 'sources_money.py', '_claims_available', ('feature:billing.offline_claims',),
                                       _hub_flag('sources_money', '_claims_available', True)),
    'r24_live_roles': value_case(HUB + 'sources_programme.py', '_live_roles',
                                 ('feature:events.hackathons', 'feature:events.mentoring', 'feature:events.volunteering'),
                                 _live_roles),
    'r24_price_drop': value_case(APPS + 'payments/price_drop/hook.py', 'on_price_change',
                                 ('feature:charges.price_drop_refunds',), _price_drop),
    'r24_reminder_source': value_case(APPS + 'operations/reminder_sweeper.py', '_source_enabled',
                                      ('feature:inventory.maintenance_reminders',), _reminder_source, modules=('events',)),
}
