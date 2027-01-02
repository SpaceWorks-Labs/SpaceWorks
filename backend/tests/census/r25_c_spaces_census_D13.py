"""Round 23 (lane C, `r25c`): groupings, member answers, presence, separability bridge and event-reimbursement readers.

The REAL reader runs for a `world` tenant on / off / restored. Data the switch does not decide (a member status, a
reviewer query) is seeded or stubbed at the callee's own name so the reader's own switch line runs on a real tenant.
Django is imported lazily.
"""
from tests.census.r25_c_support_census_D13 import (
    APPS, D, actor, fresh, gated, member_row, ns, person, queried, reached_or_refused, seed_member, space_case,
    surface, value_case,
)
from tests.census.r22_support_census_D13 import seed_scoped_staff
from tests.census.r15_support_census_D13 import expected_answer

MEMBERSHIP = ('membership',)
GROUPINGS = ('membership.groupings', 'membership.grouping_scoped_staff')


def _rules_for(space, key):
    from apps.groupings.scope import rules_for
    return 'rules' if rules_for(space._d13_staff, space.pk) else 'none'


def _blocking(space, key):
    from unittest import mock
    from apps.member_answers import completeness
    from apps.member_answers.views import payload
    status = {'complete': False, 'missing': [], 'schema': {}, 'answers': {}}
    with mock.patch.object(completeness, 'member_status', return_value=status):
        return payload(member_row(space))['blocking']


def seed_reminder(space):
    from apps.member_answers.models import MemberDetailsReminder
    seed_member(space)
    space._d13_r25c_reminder = MemberDetailsReminder.objects.create(makerspace=space, membership=member_row(space))


def _reminder_eligible(space, key):
    from unittest import mock
    from apps.member_answers import completeness
    from apps.member_answers.models import MemberDetailsReminder
    from apps.member_answers.notifications import _version, eligible
    reminder = MemberDetailsReminder.objects.select_related('membership').get(pk=space._d13_r25c_reminder.pk)
    envelope = ns(makerspace_id=space.pk, source_id=reminder.pk, audience='requester', revision=_version(reminder),
                  recipient_id=reminder.membership.user_id)
    with mock.patch.object(completeness, 'incomplete_ids', return_value=[reminder.membership_id]):
        return bool(eligible(envelope))


def _own_details(space, key):
    from apps.member_answers.views import own_details_membership
    return gated(lambda: own_details_membership(member_row(space).user, space.pk), key)


def seed_registration(space):
    from tests.census.r17_support_census_D13 import made_event
    from tests.events.checkin_helpers import register
    made_event(space)
    space._d13_r25c_registration = register(space._d13_event, person(space, 'attendee'))


def seed_registration_consent(space):
    from django.utils import timezone
    from apps.makerspaces.models import MakerspaceWaiver

    seed_registration(space)
    waiver = MakerspaceWaiver.objects.create(makerspace=space, is_active=True, version='v1', body='Census waiver')
    registration = space._d13_r25c_registration
    registration.host_waiver = waiver
    registration.host_waiver_version_accepted = waiver.version
    registration.host_waiver_accepted_at = timezone.now()
    registration.save(update_fields=['host_waiver', 'host_waiver_version_accepted', 'host_waiver_accepted_at'])


def _registration_consent(space, key):
    from apps.presence.guest_guard import registration_consent
    return registration_consent(space._d13_r25c_registration.member, fresh(space))


def _attendance(space, key):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from apps.events.models import EventRegistration
    from apps.presence.event_attendance import event_attendance
    registration = EventRegistration.objects.get(pk=space._d13_r25c_registration.pk)
    with CaptureQueriesContext(connection) as captured:
        event_attendance(registration)
    return 'reached' if any('FOR UPDATE' in row['sql'].upper() for row in captured.captured_queries) else 'refused'


def _renewal(space, key):
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.models import EventRegistration
    from apps.presence.renewal import renewal_expiry
    from tests.events.checkin_helpers import make_event
    registration = EventRegistration.objects.get(pk=space._d13_r25c_registration.pk)
    EventRegistration.objects.filter(pk=registration.pk).update(status='attended')
    now = timezone.now()
    row = ns(created_via_claim_session_id=None, ended_at=None, expires_at=now + timedelta(hours=1),
             event_registration_id=registration.pk)
    try:
        renewal_expiry(row, fresh(space), now=now, duration_minutes=10)
    except Exception as exc:  # noqa: BLE001 - the refusal is what the off phase observes
        expected_answer(exc)
        return 'refused'
    return 'reached'


def seed_booking(space):
    from tests.accounts.deletion_factories import booking
    space._d13_r25c_booking = booking(person(space, 'booker'), space)


def _preauthorize_self(space, key):
    from apps.separability.equipment_context_bridge import preauthorize_self
    row = space._d13_r25c_booking
    return gated(lambda: preauthorize_self(fresh(space), row.member, None, row.public_token), key)


def _preauthorize_staff(space, key):
    from apps.separability.equipment_context_bridge import preauthorize_staff
    return gated(lambda: preauthorize_staff(fresh(space), actor(), None, space._d13_r25c_booking.pk), key)


def seed_event_world(space):
    from tests.census.r17_support_census_D13 import made_event
    seed_member(space)
    made_event(space)


def _authorize(space, key):
    from apps.event_reimbursements.transactions import authorize
    from tests.census.r17_support_census_D13 import made_event  # noqa: F401
    from apps.events.models import Event
    event = Event.objects.select_related('makerspace').get(pk=space._d13_event.pk)
    return gated(lambda: authorize(member_row(space).user, event, owner=True), key)


def _check_read(space, key):
    from apps.event_reimbursements.http import check_read
    from apps.events.models import Event
    event = Event.objects.select_related('makerspace').get(pk=space._d13_event.pk)
    return gated(lambda: check_read(ns(user=member_row(space).user), event), key)


def _admin_event(space, key):
    from apps.event_reimbursements.http import admin_event
    from apps.events.models import Event
    from tests.fixed_roles.helpers import staff_account
    event = Event.objects.get(pk=space._d13_event.pk)
    booker = staff_account(space, 'r25c-booker-%d' % space.pk, 'booking_manager') if not hasattr(space, '_d13_r25c_booker') \
        else space._d13_r25c_booker
    space._d13_r25c_booker = booker
    return gated(lambda: admin_event(ns(user=booker), event.pk), key)


def _called(module, name, call):
    def run(space, key):
        from importlib import import_module
        from django.db import connection  # noqa: F401
        function = getattr(import_module(module), name)
        return call(space, getattr(function, '__wrapped__', function))
    return run


def _notice_enqueue(space, function):
    from apps.accounts.models import User
    row = ns(event=ns(makerspace=fresh(space)), member_id=0)
    return queried(lambda: function(row, 'claim_open'), User._meta.db_table)


def _queue_enqueue(space, function):
    from apps.event_reimbursements.config_models import ReimbursementProgramme
    from apps.events.models import Event
    from apps.makerspaces.models import MakerspaceMembership
    event = Event.objects.select_related('makerspace').get(pk=space._d13_event.pk)
    event.makerspace = fresh(space)
    programme = ReimbursementProgramme(pk=0, event=event)
    return queried(lambda: function(programme, operation_id='r25c', kind='queue'), MakerspaceMembership._meta.db_table)


REIMBURSEMENTS = ('events', 'event_reimbursements')
EVENTS = ('events',)
HTTP = APPS + 'event_reimbursements/http.py'

CASES = {
    'r25c_details_payload': value_case(APPS + 'member_answers/views.py', 'payload',
                                       ('membership', 'feature:membership.details_gate_access'), _blocking,
                                       modules=MEMBERSHIP, features=('membership.details_gate_access',),
                                       seed=seed_member),
    'r25c_details_reminder': value_case(APPS + 'member_answers/notifications.py', 'eligible',
                                        ('feature:membership.member_answers',), _reminder_eligible, modules=MEMBERSHIP,
                                        seed=seed_reminder),
    'r25c_own_details': space_case(APPS + 'member_answers/views.py', 'own_details_membership', ('membership',),
                                   _own_details, modules=MEMBERSHIP, features=('membership.member_answers',),
                                   seed=seed_member),
    'r25c_event_attendance': space_case(APPS + 'presence/event_attendance.py', 'event_attendance', EVENTS, _attendance,
                                        modules=('events', 'presence'), seed=seed_registration),
    'r25c_registration_consent': value_case(APPS + 'presence/guest_guard.py', 'registration_consent', EVENTS,
                                            _registration_consent, modules=('events', 'presence'),
                                            seed=seed_registration_consent),
    'r25c_renewal_expiry': space_case(APPS + 'presence/renewal.py', 'renewal_expiry', EVENTS, _renewal,
                                      modules=('events', 'presence'), seed=seed_registration),
    'r25c_preauthorize_self': space_case(APPS + 'separability/equipment_context_bridge.py', 'preauthorize_self',
                                         ('bookings',), _preauthorize_self, modules=('bookings',), seed=seed_booking),
    'r25c_reimb_authorize': space_case(APPS + 'event_reimbursements/transactions.py', 'authorize', EVENTS, _authorize,
                                       modules=REIMBURSEMENTS, seed=seed_event_world),
    'r25c_reimb_admin_event': space_case(HTTP, 'admin_event', EVENTS, _admin_event, modules=REIMBURSEMENTS,
                                         seed=seed_event_world),
    'r25c_reimb_notice': space_case(APPS + 'event_reimbursements/notices.py', 'enqueue_locked', EVENTS,
                                    _called('apps.event_reimbursements.notices', 'enqueue_locked', _notice_enqueue),
                                    modules=REIMBURSEMENTS),
    'r25c_reimb_queue': space_case(APPS + 'event_reimbursements/queue_notices.py', 'enqueue_locked', EVENTS,
                                   _called('apps.event_reimbursements.queue_notices', 'enqueue_locked', _queue_enqueue),
                                   modules=REIMBURSEMENTS, seed=seed_event_world),
}

SHADOW_PAIRS = (
    ('r25c_own_details', 'membership'),
    ('r25c_event_attendance', 'events'),
)
