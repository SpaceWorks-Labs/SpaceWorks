"""Round 24, lane D (`r25d`): notification-side readers (legacy delivery eligibility, certificate media, deferred digest,
security-purpose targets, member broadcasts).

Same contract as rounds 15-21 (the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle`, or through
`shadow_cycle` for the broadcast pair). Where a reader needs a per-person or per-source world that no existing test builds for
it, the OTHER gates of the same reader are fixed at the reader's own import names (never the switch under test), so the one
switch decides what is observed:

* `messaging.eligibility`: the retired MessagingDelivery pipeline has no live producer, so the row is a plain namespace over a
  real tenant, real account and real membership; the earlier policy gates answer ok and the personal opt-out is False. With
  `notifications` on the opt-out is read ('personal_disabled'); off it is never read and the next gate answers.
* `reminders_deferred._digest`: a real pending EmailLog; `prepare` is recorded (it only runs when digests are enabled).
* `security_purpose.target_eligible`: the designated-envelope check is fixed True; the chat leg records the endpoint check it
  reaches, the push leg records whether the device table was queried.
* `notifications_p2_broadcasts.eligible`: a real broadcast row; the manager authority check is recorded (`and` chain operand
  after `notifications`).
Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import APPS, fresh, queried, space_case, value_case

I = APPS + 'integrations/'


def seed_person(space):
    from tests.accounts.account_factories import make_membership
    from tests.census.usage_world_census_D13 import person
    user = person('d13-r25d-person-' + str(space.pk))
    make_membership(user, space)
    space._d13_r25d_user = user


def _eligibility(space, key):
    """'personal_disabled' when the personal opt-out line ran (notifications on), 'phone_unverified' when it was skipped."""
    from types import SimpleNamespace
    from unittest import mock
    from apps.integrations.messaging import eligibility as module
    row = SimpleNamespace(makerspace=fresh(space), user=space._d13_r25d_user, channel='sms', feature='hardware_requests',
                          event='accepted', audience='member', source_type='d13', source_id='1', scope={})
    with mock.patch.object(module, 'feature_available', return_value=True), \
            mock.patch.object(module, 'is_notification_enabled', return_value=True), \
            mock.patch.object(module, 'current_source', return_value=object()), \
            mock.patch.object(module, 'current_scope', return_value={}), \
            mock.patch.object(module, 'owner_matches', return_value=True), \
            mock.patch.object(module, 'has_selection', return_value=False), \
            mock.patch('apps.notifications.preferences.personal_enabled', return_value=False):
        return module.eligibility(row)


def seed_certificate(space):
    """An attended registration at a HOST space, registered via this (toggled) space: line 68 reads the host, line 69 this one."""
    from apps.events.models import EventAttendanceCertificate, EventRegistration
    from tests.census.usage_world_census_D13 import person
    from tests.events.checkin_helpers import make_event, make_space, register
    host = make_space('d13-r25d-host-' + str(space.pk))
    member = person('d13-r25d-attendee-' + str(space.pk))
    event = make_event(host)
    registration = register(event, member, status='attended')
    EventRegistration.objects.filter(pk=registration.pk).update(registered_via_makerspace=space)
    certificate = EventAttendanceCertificate.objects.create(
        registration=registration, event=event, recipient_member=member, revision=1, recipient_name=member.display_name or 'D13',
        event_title=event.title, event_starts_at=event.starts_at, event_ends_at=event.ends_at, issuer_name='D13',
        object_key=f'events/{host.pk}/d13-r25d-{space.pk}.pdf', status='active', size_bytes=5, sha256='a' * 64)
    space._d13_r25d_certificate, space._d13_r25d_user = certificate, member


def _certificate(space, key):
    """'refused' only for the typed `document_not_authorized`; 'reached' when the resolver returned the document."""
    from apps.integrations.notification_attachment_sources import DocumentDeliveryError
    from apps.integrations.notification_certificate_media import _legacy_resolver
    try:
        _legacy_resolver(space._d13_r25d_certificate.pk, makerspace_id=space.pk, recipient_id=space._d13_r25d_user.pk, revision='1')
    except DocumentDeliveryError as exc:
        return 'refused' if str(exc) == 'document_not_authorized' else 'reached'
    return 'reached'


def _digest(space, key):
    """'reached' when the digest sweep went on to prepare a queued mail (digests on), 'refused' when it skipped it."""
    from datetime import timedelta
    from types import SimpleNamespace
    from unittest import mock
    from django.utils import timezone
    from apps.integrations.models import EmailLog
    from apps.integrations.reminders_deferred import _digest as run
    user, now = space._d13_r25d_user, timezone.now()
    due = (now - timedelta(minutes=1)).isoformat()
    EmailLog.objects.create(makerspace=space, recipient=user, to_email=user.email, feature='bookings', stream='bookings',
                            event='created', audience='requester', subject='D13', text_body='D13', status='pending',
                            error=f'deferred:digest:{due}')
    seen = []
    with mock.patch('apps.integrations.delivery_sources.prepare', side_effect=lambda log: seen.append(log.pk) or False):
        run(fresh(space), SimpleNamespace(subject=f'digest:{user.pk}:{due}', due_at=now), now)
    return 'reached' if seen else 'refused'


def _envelope(space):
    from types import SimpleNamespace
    return SimpleNamespace(makerspace=fresh(space), recipient_id=space._d13_r25d_user.pk)


def _security_chat(space, key):
    """'reached' when the chat leg got as far as the endpoint check (the `notifications` operand was true)."""
    from unittest import mock
    from apps.integrations import notification_resolution as resolution
    from apps.integrations import security_purpose as module
    with mock.patch.object(module, 'eligible', return_value=True), \
            mock.patch.object(resolution, 'endpoint_eligible', return_value=False) as endpoint:
        module.target_eligible(_envelope(space), 'telegram', None)
    return 'reached' if endpoint.called else 'refused'


def _security_push(space, key):
    from unittest import mock
    from apps.integrations import security_purpose as module
    from apps.integrations.models_push import PushDevice
    with mock.patch.object(module, 'eligible', return_value=True), \
            mock.patch('apps.integrations.push.push_configured', return_value=True):
        return queried(lambda: module.target_eligible(_envelope(space), 'native_push'), PushDevice._meta.db_table)


def seed_broadcast(space):
    from apps.notifications.models_broadcasts import MemberBroadcast
    from tests.accounts.account_factories import make_staff
    seed_person(space)
    manager = make_staff(space, username='d13-r25d-manager-' + str(space.pk))
    space._d13_r25d_broadcast = MemberBroadcast.objects.create(makerspace=space, created_by=manager, title='D13', body='D13 body')


def _broadcast(space, key):
    """'reached' when the chain got past `notifications` to the manager-authority check, 'refused' when it stopped earlier."""
    from types import SimpleNamespace
    from unittest import mock
    from apps.accounts import rbac
    from apps.makerspaces import notifications_p2_broadcasts as module
    stored = SimpleNamespace(makerspace_id=space.pk, source_id=str(space._d13_r25d_broadcast.pk))
    envelope = SimpleNamespace(makerspace_id=space.pk, source_id=stored.source_id, event='broadcast', audience='member',
                               context={'segment': {}}, revision=module.broadcast_revision(module.load(stored)),
                               recipient_id=space._d13_r25d_user.pk)
    with mock.patch.object(rbac, 'can', return_value=False) as can:
        module.eligible(envelope)
    return 'reached' if can.called else 'refused'


def _reached(key, on):
    return 'reached' if on else 'refused'


SECURITY = I + 'security_purpose.py'
CASES = {
    'r25d_eligibility': value_case(I + 'messaging/eligibility.py', 'eligibility', ('notifications',), _eligibility,
                                   lambda key, on: 'personal_disabled' if on else 'phone_unverified',
                                   modules=('notifications', 'sms'), seed=seed_person),
    'r25d_certificate_media': space_case(I + 'notification_certificate_media.py', '_legacy_resolver', ('events',), _certificate,
                                         modules=('events',), seed=seed_certificate),
    'r25d_digest': value_case(I + 'reminders_deferred.py', '_digest', ('feature:notifications.digests',), _digest, _reached,
                              modules=('notifications', 'email', 'bookings'), features=('notifications.digests',),
                              seed=seed_person),
    'r25d_security_chat': value_case(SECURITY, 'target_eligible', ('notifications',), _security_chat, _reached,
                                     modules=('notifications', 'telegram'), seed=seed_person),
    'r25d_security_push': space_case(SECURITY, 'target_eligible', ('feature:mobile.push',), _security_push,
                                     features=('mobile.push',), seed=seed_person),
    'r25d_broadcast': value_case('apps/makerspaces/notifications_p2_broadcasts.py', 'eligible', ('notifications',), _broadcast,
                                 _reached, modules=('membership', 'notifications'), features=('membership.broadcasts',),
                                 seed=seed_broadcast),
}
