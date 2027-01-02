"""Round 21 (lane A, `r25`): integrations readers (notification policy, templates, digests, resolution, Telegram room).

Same contract as rounds 15-20 (the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle`). Where the
switch only picks a branch, the observation patches the callee of the branch the switch opens at the reader's own import name
and reports whether it ran; nothing replaces the switch itself. Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import APPS, fresh, gated_any, queried, space_case, value_case
from tests.census.r25_hr_census_D13 import _person

I = APPS + 'integrations/'
MONEY = I + 'notification_catalog_money.py'


def _template(stream, key):
    def call(space, switch):
        from apps.integrations.notification_catalog_money import require_template_source
        return gated_any(lambda: require_template_source(fresh(space), stream, key))
    return call


def seed_single_programme(keep):
    """Mentoring and volunteering are one any-of source; switch the other one off so the toggled key decides alone."""
    def seed(space):
        from tests.census.switches_census_D13 import set_feature
        for other in {'events.mentoring', 'events.volunteering'} - {keep}:
            if other in set(fresh(space).enabled_features):
                set_feature(space, other, on=False)
    return seed


def _reimbursement_template(space, key):
    from apps.integrations.notification_catalog_money import require_template_source
    return gated_any(lambda: require_template_source(fresh(space), 'events', 'reimb_claim_submitted'))


def _digest(space, key):
    """Whether the digest sweep emitted its roll-up for a due digest envelope (patched at the outbox's own name)."""
    from datetime import timedelta
    from unittest import mock
    from uuid import uuid4
    from django.utils import timezone
    from apps.integrations.models import NotificationEnvelope
    from apps.integrations.notification_digest import collect_digest
    envelope = NotificationEnvelope.objects.create(
        makerspace=fresh(space), recipient=_person(space, 'd13-r25-digest'), feature='machines', stream='notifications',
        event='d13_event', audience='member', source_kind='d13.r25', dedup_key='d13-r25-' + uuid4().hex,
        timing_policy='digest', available_at=timezone.now() - timedelta(hours=1))
    with mock.patch('apps.integrations.notification_outbox.emit') as emit:
        collect_digest(envelope)
    return bool(emit.called)


def _deferred_allowed(space, key):
    """Whether the deferred-mail gate went past the digest switch to the family check (stubbed at its import name)."""
    from unittest import mock
    from apps.integrations.reminders_deferred import EmailLog, _allowed
    log = EmailLog(makerspace_id=space.pk, stream='notifications', event='daily_digest')
    with mock.patch('apps.integrations.recipients.feature_available', return_value=False) as family:
        _allowed(log, fresh(space))
    return bool(family.called)


def _support(space, key):
    from apps.integrations.notification_policy_support import support
    rows = support(fresh(space), None, 'api_access', 'platform_limit.warning', available=set())['channels']
    return any(row['channel'] == 'in_app' and row['available'] for row in rows)


def _envelope(space, **values):
    from apps.integrations.models import NotificationEnvelope
    values = {'source_kind': 'd13.r25', **values}
    return NotificationEnvelope(makerspace=fresh(space), recipient=_person(space, 'd13-r25-target'), feature='machines',
                                stream='', event='d13_event', audience='member', **values)


def _resolution(*legs):
    """`target_eligible` with the per-person and catalogue answers fixed to True, so only the toggled switch decides."""
    def call(space, key):
        from unittest import mock
        from apps.integrations import notification_resolution as resolution
        with mock.patch.object(resolution, 'personal_enabled', return_value=True), \
                mock.patch('apps.integrations.notification_catalog.is_notification_enabled', return_value=True), \
                mock.patch('apps.integrations.notification_catalog_outcomes.default_on', return_value=True), \
                mock.patch.object(resolution, 'endpoint_eligible', return_value=False) as endpoint:
            return tuple(leg(space, resolution, endpoint) for leg in legs)
    return call


def _invoice(space, resolution, endpoint):
    return bool(resolution.target_eligible(_envelope(space, source_kind='platform.hosting_invoice'), 'in_app'))


def _inbox(space, resolution, endpoint):
    return bool(resolution.target_eligible(_envelope(space), 'in_app'))


def _chat(space, resolution, endpoint):
    resolution.target_eligible(_envelope(space), 'telegram', None)
    return bool(endpoint.called)


def _push(space, key):
    from unittest import mock
    from apps.integrations import notification_resolution as resolution
    from apps.integrations.models_push import PushDevice
    with mock.patch('apps.integrations.push.push_configured', return_value=True), \
            mock.patch.object(resolution, 'personal_enabled', return_value=True), \
            mock.patch('apps.integrations.notification_catalog.is_notification_enabled', return_value=True), \
            mock.patch('apps.integrations.notification_catalog_outcomes.default_on', return_value=True):
        return queried(lambda: resolution.target_eligible(_envelope(space), 'native_push'), PushDevice._meta.db_table)


def seed_telegram_room(space):
    from apps.integrations.models_endpoints import ChannelConfiguration
    space._d13_r25_config = ChannelConfiguration.objects.create(makerspace=space, channel='telegram', provider='telegram',
                                                                enabled=True, room_enabled=True)


def _room(space, key):
    from types import SimpleNamespace
    from apps.integrations.notification_telegram import TelegramProvider
    other = SimpleNamespace(makerspace_id=-1, channel='telegram', is_active=True)
    return TelegramProvider(space._d13_r25_config)._room(other, 'd13').error_code


def _flags(*expected):
    return lambda key, on: tuple(on for _ in expected)


EVENTS = {'events', 'event_reimbursements'}
CASES = {
    'r25a_tpl_checkin': space_case(MONEY, 'require_template_source', ('feature:bookings.checkin',),
                                   _template('bookings', 'arrival_reversed'), features=('bookings.checkin',)),
    'r25a_tpl_finalists': space_case(MONEY, 'require_template_source', ('feature:events.finalists',),
                                     _template('events', 'finalists_announced'), features=('events.finalists',)),
    'r25a_tpl_hackathons': space_case(MONEY, 'require_template_source', ('feature:events.hackathons',),
                                      _template('events', 'submit'), features=('events.hackathons',)),
    'r25a_tpl_peoples': space_case(MONEY, 'require_template_source', ('feature:events.peoples_choice',),
                                   _template('events', 'peoples_choice_open'), features=('events.peoples_choice',)),
    'r25a_tpl_mentoring': space_case(MONEY, 'require_template_source', ('feature:events.mentoring',),
                                     _template('events', 'contribution_update'), features=('events.mentoring',),
                                     seed=seed_single_programme('events.mentoring')),
    'r25a_tpl_volunteering': space_case(MONEY, 'require_template_source', ('feature:events.volunteering',),
                                        _template('events', 'contribution_update'), features=('events.volunteering',),
                                        seed=seed_single_programme('events.volunteering')),
    'r25a_tpl_events': space_case(MONEY, 'require_template_source', ('events',), _reimbursement_template,
                                  modules=tuple(EVENTS)),
    'r25a_tpl_reimbursements': space_case(MONEY, 'require_template_source', ('event_reimbursements',),
                                          _reimbursement_template, modules=tuple(EVENTS)),
    'r25a_digest': value_case(I + 'notification_digest.py', 'collect_digest', ('feature:notifications.digests',), _digest,
                              features=('notifications.digests',)),
    'r25a_deferred_allowed': value_case(I + 'reminders_deferred.py', '_allowed', ('feature:notifications.digests',),
                                        _deferred_allowed, features=('notifications.digests',)),
    'r25a_support': value_case(I + 'notification_policy_support.py', 'support', ('notifications',), _support),
    'r25a_target_inbox': value_case(I + 'notification_resolution.py', 'target_eligible', ('feature:notifications.member_inbox',),
                                    _resolution(_invoice, _inbox), _flags(1, 2), features=('notifications.member_inbox',),
                                    modules=('notifications',)),
    'r25a_target_notifications': value_case(I + 'notification_resolution.py', 'target_eligible', ('notifications',),
                                            _resolution(_invoice, _inbox, _chat), _flags(1, 2, 3), features=('notifications.member_inbox',),
                                            modules=('notifications', 'telegram')),
    'r25a_target_push': space_case(I + 'notification_resolution.py', 'target_eligible', ('feature:mobile.push',), _push,
                                   features=('mobile.push',)),
    'r25a_room': value_case(I + 'notification_telegram.py', 'TelegramProvider._room', ('notifications',), _room,
                            lambda key, on: 'invalid_endpoint' if on else 'not_configured', modules=('notifications', 'telegram'),
                            seed=seed_telegram_room),
}
