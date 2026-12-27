"""Round 18 (part e): equipment-context bridge, link webhooks, warranty host readers, broadcast segments.

Row-bound or query-observed like the other round-18 files; each reader runs for real against the seeded row it
looks up, on / off / restored, and the expectation is the reader's own contract.
"""
from datetime import date

from tests.census.r17_services_census_D13 import seed_booking
from tests.census.r18_extra_census_D13 import seed_registration
from tests.census.r18_support_census_D13 import (
    APPS, actor, fresh, gated, http_status, ns, queried, request_of, seed_member, space_case, value_case,
)
from tests.census.r15_support_census_D13 import expected_answer


def seed_asset(space):
    from tests.census.r15_support_census_D13 import seed_inventory
    seed_inventory(space)


def _table(module, name):
    import importlib
    return getattr(importlib.import_module(module), name)._meta.db_table


def _preauthorize_self(space, key):
    from apps.separability.equipment_context_bridge import preauthorize_self
    return gated(lambda: preauthorize_self(fresh(space), space._d13_member.user, space._d13_registration.pk, None), key)


def _preauthorize_staff_event(space, key):
    from apps.separability.equipment_context_bridge import preauthorize_staff
    return gated(lambda: preauthorize_staff(fresh(space), actor(), space._d13_registration.pk, None), key)


def _preauthorize_staff_booking(space, key):
    from apps.separability.equipment_context_bridge import preauthorize_staff
    return gated(lambda: preauthorize_staff(fresh(space), actor(), None, space._d13_booking.pk), key)


def _link_webhook(event):
    def call(space, key):
        from apps.integrations.link_webhooks import link_webhook
        return queried(lambda: link_webhook(fresh(space), event, event_id=1, booking_id=1, request_id=1),
                       _table('apps.integrations.models', 'NotificationPreference'))
    return call


def _asset_view(space, key):
    from apps.inventory.models import InventoryAsset
    from apps.warranty.views import AssetWarrantyView
    asset = InventoryAsset.objects.get(makerspace=space)
    return gated(lambda: AssetWarrantyView()._asset(request_of(), asset.pk), key)


def _asset_hosts(space, key):
    from apps.warranty.views_report import _asset_hosts as run
    return queried(lambda: list(run(actor(), fresh(space), date.today(), {})),
                   _table('apps.inventory.models', 'InventoryAsset'))


def _segment(space, key):
    from apps.makerspaces.notifications_p2_broadcasts import _segment as run
    return queried(lambda: run(fresh(space), {'certification_id': 1}), _table('apps.machines.models', 'CertificationType'))


def _source_live(space, key):
    from apps.events.profile_photos.policy import source_live
    from apps.makerspaces.models import MakerspaceMembership
    membership = MakerspaceMembership.objects.select_related('makerspace', 'user').get(pk=space._d13_member.pk)
    return bool(source_live(ns(membership=membership), membership.user_id))


def seed_member_request(space):
    from tests.accounts.deletion_factories import request
    seed_member(space)
    space._d13_request = request(space._d13_member.user, space)


def seed_station(space):
    from apps.makerspaces.models import Station
    space._d13_station = Station.objects.create(makerspace=space, kind='scanner', name='d13-r18-station')
    from tests.census.r17_support_census_D13 import made_staff
    made_staff(space, 'machine_manager')  # standing without MANAGE_MAKERSPACE: its 403 path runs the `before=` hook


def _withdraw(space, key):
    from apps.hardware_requests.loan_depth_views import MemberRequestWithdrawView
    request = ns(user=space._d13_member.user, data={})
    return gated(lambda: MemberRequestWithdrawView().post(request, space.pk, space._d13_request.pk), key)


def _managed_station(space, key):
    from apps.makerspaces.station_views_admin import _managed_station as run
    # `_managed_station` reads the kiosk switch twice: the `before=` hook that only the 403 path runs (staff with standing and
    # without the action, 1169) and the explicit `require_feature` the manager passes through. Both run in every phase.
    answers = {gated(lambda: run(actor(), space._d13_station.pk), key),
               gated(lambda: run(space._d13_staff, space._d13_station.pk), key)}
    return answers.pop() if len(answers) == 1 else 'mixed'


def _money_digest(space, key):
    from apps.integrations.notification_money_timing import digest
    return queried(lambda: digest(fresh(space), actor(), 'events', 'reimbursement.queue', 'event.reimbursement.queue'),
                   _table('apps.integrations.models_timing', 'NotificationTimingPolicy'))


def _emit_digest(space, key):
    from apps.integrations.notification_outbox import emit
    try:
        emit(makerspace=fresh(space), recipient=actor(), feature='events', stream='events', event='d13_digest',
             audience='member', dedup_key='d13-r18-digest', source_kind='d13.r18', source_id='1',
             timing_policy='digest')
    except ValueError as exc:
        if str(exc) != 'Email digests are disabled':
            raise
        return 'refused'
    except Exception as exc:  # noqa: BLE001 - raised after the switch was read
        expected_answer(exc)
        return 'reached'
    return 'reached'


def _timing_options(space, key):
    from apps.integrations.timing_settings import update_policy
    values = {'event_options': {'reimbursement.queue': {'digest': True}}}
    return gated(lambda: update_policy(actor(), fresh(space), values), key)


def _linked_sections(marker):
    def call(space, key):
        import json
        response = http_status(space, 'get', 'finance-event-linked', (space.pk, space._d13_event.pk))
        return marker in json.dumps(getattr(response, 'data', None), default=str)
    return call


def seed_event_for_finance(space):
    from tests.census.r17_support_census_D13 import made_event
    made_event(space)


CASES = {
    'r18_preauthorize_self': space_case(APPS + 'separability/equipment_context_bridge.py', 'preauthorize_self',
                                        ('events',), _preauthorize_self, modules=('events',),
                                        seed=seed_registration),
    'r18_preauthorize_staff_event': space_case(APPS + 'separability/equipment_context_bridge.py',
                                               'preauthorize_staff', ('events',), _preauthorize_staff_event,
                                               seed=seed_registration),
    'r18_preauthorize_staff_booking': space_case(APPS + 'separability/equipment_context_bridge.py',
                                                 'preauthorize_staff', ('bookings',), _preauthorize_staff_booking,
                                                 seed=seed_booking),
    'r18_link_events': space_case(APPS + 'integrations/link_webhooks.py', 'link_webhook', ('events',),
                                  _link_webhook('event_booking_linked'), modules=('bookings',)),
    'r18_link_bookings': space_case(APPS + 'integrations/link_webhooks.py', 'link_webhook', ('bookings',),
                                    _link_webhook('event_booking_linked'), modules=('events',)),
    'r18_link_loans': space_case(APPS + 'integrations/link_webhooks.py', 'link_webhook', ('request_workflow',),
                                 _link_webhook('event_loan_linked'), modules=('events',)),
    'r18_asset_view': space_case(APPS + 'warranty/views.py', 'AssetWarrantyView._asset', ('staff_admin',), _asset_view,
                                 seed=seed_asset),
    'r18_asset_hosts': space_case(APPS + 'warranty/views_report.py', '_asset_hosts', ('staff_admin',), _asset_hosts,
                                  features=('inventory.warranty',)),
    'r18_segment': space_case(APPS + 'makerspaces/notifications_p2_broadcasts.py', '_segment', ('machines',),
                              _segment),
    'r18_source_live': value_case(APPS + 'events/profile_photos/policy.py', 'source_live', ('membership',),
                                  _source_live, seed=seed_member),
    'r18_withdraw': space_case(APPS + 'hardware_requests/loan_depth_views.py', 'MemberRequestWithdrawView.post',
                               ('feature:loans.enabled',), _withdraw, modules=('request_workflow',),
                               features=('loans.enabled',), seed=seed_member_request),
    'r18_managed_station': space_case(APPS + 'makerspaces/station_views_admin.py', '_managed_station',
                                      ('feature:inventory.kiosk',), _managed_station, features=('inventory.kiosk',),
                                      seed=seed_station),
    'r18_money_digest': space_case(APPS + 'integrations/notification_money_timing.py', 'digest',
                                   ('feature:notifications.digests',), _money_digest,
                                   features=('notifications.digests',)),
    'r18_emit_digest': space_case(APPS + 'integrations/notification_outbox.py', 'emit',
                                  ('feature:notifications.digests',), _emit_digest,
                                  features=('notifications.digests',)),
    'r18_timing_options': space_case(APPS + 'integrations/timing_settings.py', 'update_policy',
                                     ('event_reimbursements', 'events'), _timing_options,
                                     modules=('events', 'event_reimbursements', 'notifications')),
    'r18_linked_budget': value_case(APPS + 'payments/event_linked_finance.py', 'linked_finance',
                                    ('feature:finance.ledger',), _linked_sections('payments.EventFinanceBudget'),
                                    modules=('events',), features=('finance.ledger',), seed=seed_event_for_finance),
    'r18_linked_reimbursements': value_case(APPS + 'payments/event_linked_finance.py', 'linked_finance',
                                            ('event_reimbursements',), _linked_sections('"reimbursements"'),
                                            modules=('events',), features=('finance.ledger',),
                                            seed=seed_event_for_finance),
}
