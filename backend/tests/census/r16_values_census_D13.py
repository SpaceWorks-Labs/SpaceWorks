"""Round 16: value readers - the reader answers a different value (a section, a flag, a channel) when its switch is off."""
from types import SimpleNamespace

from tests.census.r16_support_census_D13 import (
    actor, fresh, off_only, stand_in, value_case,
)

APPS = 'apps/'
FEATURE = 'hardware_requests'
CHANNEL_OF = {'email': 'email', 'sms': 'sms', 'whatsapp': 'whatsapp', 'feature:mobile.push': 'native_push'}


def seed_prefs(space):
    """Explicit (feature, channel) cells so the catalogue default never decides what these readers answer."""
    from apps.integrations.models_notifications import NotificationPreference
    for channel in ('email', 'in_app', 'sms', 'whatsapp', 'native_push'):
        NotificationPreference.objects.create(makerspace=space, feature=FEATURE, channel=channel, enabled=True)


def seed_digest(space):
    from apps.notifications.models_inbox import MemberNotificationPreference
    MemberNotificationPreference.objects.create(makerspace=space, user=actor(), feature=FEATURE, channel='email',
                                                enabled=True, daily_digest=True)


def _timing_payload(space, key):
    from apps.integrations.models_timing import NotificationTimingPolicy
    from apps.integrations.views_timing import payload
    offered = payload(NotificationTimingPolicy(), fresh(space))['available_event_options']
    return any(not option.startswith('event_payout.') for option in offered)


def _push_section(space, key):
    from apps.integrations.health_status import _push_section
    return _push_section(fresh(space))['enabled']


def _channel_available(space, key):
    from apps.notifications.preferences import channel_available
    return channel_available(fresh(space), FEATURE, CHANNEL_OF[key])


def _available_channels(space, key):
    from apps.integrations.notification_availability import available_channels
    return {'feature:notifications.member_inbox': 'in_app', 'feature:mobile.push': 'native_push'}[key] in (
        available_channels(fresh(space), FEATURE))


def _module_blocks(space, key):
    from apps.integrations.dispatch_channels import channel_module_blocks
    return channel_module_blocks(fresh(space), 'in_app')


def _actionable_pair():
    from apps.integrations.notification_catalog import FEATURE_EVENTS
    from apps.integrations.push_categories import FEATURE_CHANNELS, actionable
    return next((feature, event) for feature in sorted(FEATURE_CHANNELS) for event in FEATURE_EVENTS.get(feature, ())
                if actionable(feature, event))


def _category(space, key):
    from apps.integrations.push_categories import category_for
    feature, event = _actionable_pair()
    return category_for(fresh(space), feature, event, has_inbox_row=key == 'feature:notifications.inbox_snooze')


def _category_expect(key, on):
    if key == 'feature:mobile.watch_actions':
        return 'sw.open' if on else None
    return 'sw.inbox.snooze' if on else 'sw.inbox'


def _digest_due(space, key):
    from django.utils import timezone
    from apps.integrations.digests import digest_due
    return digest_due(fresh(space), actor().pk, FEATURE, timezone.now()) is not None


def _pay_links(space, key):
    from apps.payments.payment_rows_l5 import staff_row_context
    return space.pk in staff_row_context([SimpleNamespace(pk=0, makerspace_id=space.pk, member_id=None)])['pay_links']


def _offline_claims(space, key):
    from apps.payments.payment_rows_l5 import member_offline_context
    return space.pk in member_offline_context([SimpleNamespace(
        pk=0, makerspace_id=space.pk, status='paid_online', subject_type='donation')])['enabled']


def _donations(space, key):
    from apps.inventory.public_offers import _donations
    return bool(_donations(fresh(space), {space.pk}))


def _donation_page(space, key):
    from tests.census.r16_support_census_D13 import http_status
    return bool(http_status(space, 'get', 'public-donation-page', (space.slug,)).data.get('recurring_available'))


def _printing_stats(space, key):
    from apps.inventory.public_stats import _printing_stats
    return _printing_stats(fresh(space)) is None


def _supervisee_pool(space, key):
    from apps.machines.views_supervised import supervisee_pool
    return len(supervisee_pool(stand_in(space, event_id=1)).children) > 1


SECTION_OF = {'feature:loans.enabled': 'loans', 'machines': 'machines', 'bookings': 'bookings', 'events': 'events'}


def _member_usage(space, key):
    from apps.makerspaces.member_usage_service import member_usage
    return SECTION_OF[key] in member_usage(fresh(space), actor())


def _allowance(space, key):
    from apps.inventory.availability_loan_limits import borrower_allowance
    return borrower_allowance(fresh(space), actor()) is not None


def _live_plans(space, key):
    from apps.inventory.views_consumable_sources import _live_plans
    reverse = 'eventconsumableplancontext' if key == 'events' else 'bookingconsumableplancontext'
    return reverse in str(_live_plans(fresh(space)).query)


def _source_available(space, key):
    from apps.makerspaces.public_stats_catalogue import source_available
    return source_available(fresh(space), 'lending.loans')


def _feed_bookings(space, key):
    from apps.events.calendar_feed_combined import _bookings
    return _bookings(fresh(space), actor()) is None


def _sponsor_present(space, key):
    from apps.makerspaces.guest_pass_issue import _sponsor_present
    return _sponsor_present(actor(), fresh(space))


def _profile_activity(space, key):
    from apps.makerspaces.profile_services import profile_activity
    return 'events_attended' in profile_activity(SimpleNamespace(makerspace=fresh(space), user=actor()))


def _derived(space, key):
    from apps.makerspaces.public_page_derived import derived_payload
    owner = fresh(space)
    stats = {'show_published_event_count': True, 'show_public_inventory_units': False,
             'publish_public_member_count': False}
    return (derived_payload('space', owner, 'upcoming_events', {}) is not None
            and derived_payload('space', owner, 'stats', stats) is not None)


P = APPS + 'integrations/'
CASES = {
    'r16_timing_payload': value_case(APPS + 'integrations/views_timing.py', 'payload', ('events', 'event_reimbursements'),
                                     _timing_payload, modules=('events', 'event_reimbursements')),
    'r16_push_section': value_case(P + 'health_status.py', '_push_section', ('feature:mobile.push',), _push_section,
                                   features=('mobile.push',)),
    'r16_channel_available': value_case(APPS + 'notifications/preferences.py', 'channel_available',
                                        tuple(CHANNEL_OF), _channel_available, features=('mobile.push',),
                                        seed=seed_prefs),
    'r16_available_channels': value_case(P + 'notification_availability.py', 'available_channels',
                                         ('feature:notifications.member_inbox', 'feature:mobile.push'),
                                         _available_channels, features=('notifications.member_inbox', 'mobile.push'),
                                         seed=seed_prefs),
    'r16_module_blocks': value_case(P + 'dispatch_channels.py', 'channel_module_blocks', ('notifications',),
                                    _module_blocks, off_only),
    'r16_category_for': value_case(P + 'push_categories.py', 'category_for',
                                   ('feature:mobile.watch_actions', 'feature:notifications.inbox_snooze'), _category,
                                   _category_expect, features=('mobile.watch_actions', 'notifications.inbox_snooze')),
    'r16_digest_due': value_case(P + 'digests.py', 'digest_due', ('feature:notifications.digests',), _digest_due,
                                 features=('notifications.digests',), seed=seed_digest),
    'r16_pay_links_context': value_case(APPS + 'payments/payment_rows_l5.py', 'staff_row_context',
                                        ('feature:billing.pay_links',), _pay_links, features=('billing.pay_links',)),
    'r16_offline_context': value_case(APPS + 'payments/payment_rows_l5.py', 'member_offline_context',
                                      ('feature:billing.offline_claims',), _offline_claims,
                                      features=('billing.offline_claims',)),
    'r16_donations_offer': value_case(APPS + 'inventory/public_offers.py', '_donations', ('feature:finance.donations',),
                                      _donations, features=('finance.donations',)),
    'r16_donation_page': value_case(APPS + 'payments/donations/views_public.py', 'DonationPageView.get',
                                    ('feature:finance.recurring_donations',), _donation_page,
                                    features=('finance.donations', 'finance.recurring_donations')),
    'r16_printing_stats': value_case(APPS + 'inventory/public_stats.py', '_printing_stats', ('machine_service',),
                                     _printing_stats, off_only),
    'r16_supervisee_pool': value_case(APPS + 'machines/views_supervised.py', 'supervisee_pool', ('events',),
                                      _supervisee_pool, modules=('machines',)),
    'r16_member_usage': value_case(APPS + 'makerspaces/member_usage_service.py', 'member_usage', tuple(SECTION_OF),
                                   _member_usage),
    'r16_allowance': value_case(APPS + 'inventory/availability_loan_limits.py', 'borrower_allowance',
                                ('feature:loans.limits',), _allowance, features=('loans.limits',)),
    'r16_live_plans': value_case(APPS + 'inventory/views_consumable_sources.py', '_live_plans', ('events', 'bookings'),
                                 _live_plans, off_only),
    'r16_source_available': value_case(APPS + 'makerspaces/public_stats_catalogue.py', 'source_available',
                                       ('request_workflow',), _source_available),
    'r16_feed_bookings': value_case(APPS + 'events/calendar_feed_combined.py', '_bookings', ('bookings',),
                                    _feed_bookings, off_only),
    'r16_sponsor_present': value_case(APPS + 'makerspaces/guest_pass_issue.py', '_sponsor_present', ('presence',),
                                      _sponsor_present, off_only),
    'r16_profile_activity': value_case(APPS + 'makerspaces/profile_services.py', 'profile_activity', ('events',),
                                       _profile_activity),
    'r16_derived_payload': value_case(APPS + 'makerspaces/public_page_derived.py', 'derived_payload', ('events',),
                                      _derived),
}
