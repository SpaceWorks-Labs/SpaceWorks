"""Round 16 (part b): value readers - tax, quiet hours, unsubscribe link, watch owner, price drop, cards, meters."""
from types import SimpleNamespace

from tests.census.r16_support_census_D13 import actor, fresh, value_case

APPS = 'apps/'
P = APPS + 'integrations/'
FEATURE = 'hardware_requests'


def _sibling_off(*siblings):
    def seed(space):
        from tests.census.switches_census_D13 import set_feature
        for sibling in siblings:
            if sibling in set(fresh(space).enabled_features or []):
                set_feature(space, sibling, False)
    return seed


def seed_tax(space):
    from apps.payments.tax.models_tax import MakerspaceTaxSettings
    MakerspaceTaxSettings.objects.create(makerspace=space, mode='single', tax_name='D13')


def seed_quiet(space):
    from datetime import time
    from apps.integrations.models_timing import NotificationTimingPolicy
    NotificationTimingPolicy.objects.create(makerspace=space, quiet_start=time(0, 0), quiet_end=time(23, 59),
                                            channels=['email'])


def _tax_settings(space, key):
    from apps.payments.tax.snapshot import live_settings
    return live_settings(fresh(space)) is not None


def _quiet_until(space, key):
    from datetime import datetime, timezone
    from apps.integrations.quiet_hours import quiet_until
    return quiet_until(fresh(space), 'email', datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)) is not None


def _signed_link(space, key):
    from django.test import override_settings
    from apps.integrations.email_preferences import _signed_link
    log = SimpleNamespace(makerspace_id=space.pk, recipient_id=actor().pk, feature=FEATURE, stream='d13', event='d13',
                          makerspace=fresh(space))
    with override_settings(PUBLIC_APP_BASE_URL='https://d13.example.test'):
        return _signed_link(log) is not None


def _owner_matches(space, key):
    from apps.integrations.messaging.sources import owner_matches
    delivery = SimpleNamespace(source_type='inventory_watch', user_id=1, makerspace=fresh(space))
    row = SimpleNamespace(user_id=1, product=SimpleNamespace(is_public=True, is_archived=False, available_quantity=5))
    return bool(owner_matches(delivery, row))


def _price_drop(space, key):
    from apps.events.ticketing_edit import _price_drop
    row = SimpleNamespace(pricing_mode='fixed', amount=10)
    return bool(_price_drop(SimpleNamespace(makerspace=fresh(space)), row, ['amount'], {'amount': 5}))


def _card_settings(space, key):
    from apps.card_designs.views_staff_card_output import _settings
    return _settings(fresh(space))['auto_issue' if key.endswith('auto_issue') else 'desk_print']


def _wallet_update(space, key):
    from apps.card_designs.wallet.service import update_allowed
    kind = 'event_card' if key == 'feature:events.wallet_passes' else 'member_card'
    return update_allowed(kind, SimpleNamespace(makerspace=fresh(space)), SimpleNamespace(voided_at=None),
                          {'standing': 'd13-live'})


def _group(group):
    def call(space, key):
        from apps.card_designs.views_approval import _group_available
        return _group_available(fresh(space), group)
    return call


def _meter(space, key):
    from rest_framework.exceptions import ValidationError
    from apps.maintenance.meters import validate_meter
    schedule = SimpleNamespace(trigger='usage', machine=SimpleNamespace(makerspace=fresh(space)),
                               usage_hours=None, job_count=None)
    try:
        validate_meter(schedule)
    except ValidationError as exc:
        detail = exc.detail['trigger']
        return str(detail if isinstance(detail, str) else detail[0])
    return 'no refusal'


def _meter_expect(key, on):
    return 'A positive hours or jobs threshold is required.' if on else 'Usage-based maintenance is disabled.'


CASES = {
    'r16_price_drop': value_case(APPS + 'events/ticketing_edit.py', '_price_drop',
                                 ('feature:charges.price_drop_refunds',), _price_drop,
                                 features=('charges.price_drop_refunds',)),
    'r16_card_settings': value_case(APPS + 'card_designs/views_staff_card_output.py', '_settings',
                                    ('feature:membership.card_desk_print', 'feature:membership.staff_cards_auto_issue'),
                                    _card_settings, modules=('membership',),
                                    features=('membership.card_desk_print', 'membership.staff_cards_auto_issue')),
    'r16_wallet_update': value_case(APPS + 'card_designs/wallet/service.py', 'update_allowed',
                                    ('feature:events.wallet_passes', 'feature:membership.wallet_passes'),
                                    _wallet_update, features=('events.wallet_passes', 'membership.wallet_passes')),
    'r16_group_membership': value_case(APPS + 'card_designs/views_approval.py', '_group_available', ('membership',),
                                       _group('membership')),
    'r16_group_events': value_case(APPS + 'card_designs/views_approval.py', '_group_available', ('events',),
                                   _group('events'), features=('events.id_cards',)),
    'r16_group_id_cards': value_case(APPS + 'card_designs/views_approval.py', '_group_available',
                                     ('feature:events.id_cards',), _group('events'), features=('events.id_cards',),
                                     seed=_sibling_off('events.ticket_designs')),
    'r16_group_tickets': value_case(APPS + 'card_designs/views_approval.py', '_group_available',
                                    ('feature:events.ticket_designs',), _group('events'),
                                    features=('events.ticket_designs',), seed=_sibling_off('events.id_cards')),
    'r16_meter': value_case(APPS + 'maintenance/meters.py', 'validate_meter', ('feature:maintenance.meters',), _meter,
                            _meter_expect, features=('maintenance.meters',)),
    'r16_tax_settings': value_case(APPS + 'payments/tax/snapshot.py', 'live_settings', ('feature:billing.tax',),
                                   _tax_settings, features=('billing.tax',), seed=seed_tax),
    'r16_quiet_until': value_case(P + 'quiet_hours.py', 'quiet_until', ('feature:notifications.quiet_hours',),
                                  _quiet_until, features=('notifications.quiet_hours',), seed=seed_quiet),
    'r16_signed_link': value_case(P + 'email_preferences.py', '_signed_link',
                                  ('feature:notifications.member_preferences',), _signed_link,
                                  features=('notifications.member_preferences',)),
    'r16_owner_matches': value_case(P + 'messaging/sources.py', 'owner_matches',
                                    ('feature:inventory.notify_when_back',), _owner_matches,
                                    features=('inventory.notify_when_back',)),
}
