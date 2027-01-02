"""Lending, message, public-projection, maintenance and report readers (on / off / restored).

The REAL reader runs for a tenant holding what it needs. Readers that write assert that the switched-off phase wrote
nothing. Registered through `r14_cases_census_D13.lane_modules()`. Django is imported lazily.
"""
from unittest import mock

from tests.census.r14_support_census_D13 import reached_or_refused, truthy
from tests.census.r18_support_census_D13 import APPS, D, actor, fresh, gated, member_row, ns, seed_member, seed_person
from tests.census.r25_c_support_census_D13 import typed

HR = APPS + 'hardware_requests/'
QUIZ = 'feature:membership.quizzes'


def _next(space):
    """A fresh number per phase, for readers that must meet a new person or row each time."""
    space._d13_k = getattr(space, '_d13_k', 0) + 1
    return space._d13_k


def _new_person(space):
    from tests.census.usage_world_census_D13 import person
    return person('d13-r25k-%s-%s' % (space.pk, _next(space)))


def _issue_demands(space, key):
    """A reviewed issue asks the borrower for membership (and its waiver) only where memberships exist."""
    from apps.hardware_requests import borrower_demands
    from apps.separability import equipment_context_bridge
    items = mock.Mock()
    items.filter.return_value.select_related.return_value = []
    request = ns(makerspace=fresh(space), requester=space._d13_member.user, items=items,
                 anonymous_idempotency_key_fingerprint='', anonymous_payload_fingerprint='')
    with mock.patch.object(borrower_demands, 'admit_handout_borrower') as asked, \
            mock.patch.object(borrower_demands, 'require_handout_items'), \
            mock.patch.object(equipment_context_bridge, 'has_event_context', return_value=False):
        borrower_demands._demands(request)
    return 'asked' if asked.called else 'not asked'


def _replay_demands(space, key):
    """A replayed handover records a missing membership only where memberships exist."""
    from apps.hardware_requests.borrower_demands import unmet_issue_demands
    from apps.separability import equipment_context_bridge
    items = mock.Mock()
    items.filter.return_value.select_related.return_value = []
    request = ns(makerspace=fresh(space), requester=space._d13_person, items=items,
                 anonymous_idempotency_key_fingerprint='', anonymous_payload_fingerprint='')
    with mock.patch.object(equipment_context_bridge, 'has_event_context', return_value=False):
        return unmet_issue_demands(request)


def seed_new_waiver(space):
    from apps.makerspaces.models import MakerspaceWaiver
    seed_member(space)
    MakerspaceWaiver.objects.create(makerspace=space, version='d13-2', body='Rules', is_active=True)


def _issue_waiver(space, key):
    from apps.hardware_requests.guest_lending import require_member_waiver
    from apps.presence.guard import WaiverAcceptanceRequired
    try:
        require_member_waiver(ns(makerspace=fresh(space), requester=space._d13_member.user))
    except WaiverAcceptanceRequired:
        return 'required'
    return 'ok'


def seed_public_catalogue(space):
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=space.pk).update(public_site_enabled=True, public_inventory_enabled=True)


def _lends_in_public(space, key):
    from unittest import mock
    from apps.hardware_requests.public_lending import lends_in_public
    if key != 'feature:loans.enabled':
        return lends_in_public(fresh(space))
    # With lending off both modules already answer off, so the feature read on the next line is never reached through
    # them. They are held on here, so that the feature check has to refuse on its own.
    with mock.patch('apps.makerspaces.platform.module_enabled', side_effect=lambda makerspace, module_key: True):
        return lends_in_public(fresh(space))


def _gives_in_public(space, key):
    from apps.payments.donations.views_member import gives_in_public
    return gives_in_public(fresh(space))


def _walk_in_offer(space, key):
    from django.db import transaction
    from apps.accounts import walk_in_contact
    from apps.accounts.models import User
    from apps.audit.models import AuditLog
    user = _new_person(space)
    User.objects.filter(pk=user.pk).update(is_walk_in=True, email='d13-walk-%s@example.test' % user.pk)
    user.refresh_from_db()
    logs = AuditLog.objects.filter(action=walk_in_contact.SENT, makerspace=space)
    before = logs.count()
    with mock.patch.object(walk_in_contact, '_mail') as mail, transaction.atomic():
        sent = walk_in_contact.offer(actor(), fresh(space), user)
    assert logs.count() - before == int(sent) == mail.call_count
    return sent


def seed_borrower(space):
    from tests.return_helpers import make_product
    seed_member(space)
    space._d13_product = make_product(space, 'd13 r25k loan', is_consumable=False)


def _loan_due(space, key):
    from django.urls import reverse
    url = reverse('hardware_requests:direct-loan-due', args=[space.pk])
    response = space._d13_settings_client.get(url, {'borrower_id': space._d13_member.user.pk,
                                                    'product_id': space._d13_product.pk})
    answer = typed(response, key)
    if answer == 'reached':
        assert response.status_code == 200 and response.data['due_at'], response.data
    return answer


def _issue_check_in(space, key):
    from apps.hardware_requests.guest_lending import require_checked_in
    from apps.presence.guard import PresenceRequired
    try:
        require_checked_in(ns(makerspace=fresh(space), requester=space._d13_member.user))
    except PresenceRequired:
        return 'required'
    return 'ok'


def _installation(space, key):
    from apps.integrations.notification_slack_installation import verify_installation
    return gated(lambda: verify_installation(fresh(space), 'mattermost', {'credentials': {'d13': 'x'}}), key)


def _sender_notice(space, key):
    from django.test import TestCase
    from apps.integrations.sender_change_notice import tell_spaces
    from apps.makerspaces.models import Makerspace
    from apps.notifications.models import Notification
    rows = Notification.objects.filter(makerspace=space, event='platform.sender_changed')
    before = rows.count()
    with TestCase.captureOnCommitCallbacks(execute=True):  # the notice is written after the commit
        tell_spaces('organization_email', None, spaces=Makerspace.objects.filter(pk=space.pk),
                    message=lambda: ('d13 sender', 'd13 sender changed'))
    return rows.count() - before


def seed_stats_event(space):
    from apps.makerspaces.models import Makerspace
    from tests.events.checkin_helpers import make_event
    Makerspace.objects.filter(pk=space.pk).update(public_stats_sections='events')
    space._d13_event = make_event(space)


def _stats_key(space, key):
    """Whether a listed event's card is part of the public stats cache key."""
    from apps.events.models import Event
    from apps.inventory.public_stats_cache import _key
    before = _key(fresh(space))
    Event.objects.filter(pk=space._d13_event.pk).update(title='d13 renamed %s' % _next(space))
    return _key(fresh(space)) != before


def seed_quiz_machine(space):
    from apps.forms_quiz.models import Quiz
    from apps.machines.models import Machine
    from tests.census.usage_world_census_D13 import machine
    seed_member(space)
    quiz = Quiz.objects.create(makerspace=space, title='d13 r25k quiz', schema={})
    row = machine(space)[1]
    Machine.objects.filter(pk=row.pk).update(required_quiz=quiz)
    space._d13_quiz, space._d13_machine = quiz, row


def _quiz_offer(space, key):
    from apps.machines.access_grants import quiz_offer
    from apps.machines.models import Machine
    row = Machine.objects.select_related('makerspace', 'required_quiz').get(pk=space._d13_machine.pk)
    return quiz_offer(space._d13_member.user, row)['quiz_id'] == space._d13_quiz.pk


def _outage_on(space, key):
    from apps.maintenance.repairs.machine_outage_notices import _on
    return bool(_on(fresh(space)))


def seed_meter(space):
    from datetime import date, timedelta
    from apps.maintenance.models import MaintenanceSchedule
    from tests.census.usage_world_census_D13 import machine
    MaintenanceSchedule.objects.create(machine=machine(space)[1], description='d13 r25k', interval_days=30,
                                       next_due=date.today() + timedelta(days=30), trigger='usage', usage_hours=5)


def _my_maintenance(space, key):
    """The schedule stays listed; its meter readings show only while meters are on."""
    from django.urls import reverse
    response = space._d13_settings_client.get(reverse('admin-my-maintenance', args=[space.pk]))
    assert response.status_code == 200, response.data
    row, = response.data['machine_schedules']
    return row['meter_hours'] is not None


def _showcase_check_in(space, key):
    from apps.operations.management.commands._showcase_requests import RequestSeeder
    from apps.presence.models import PresenceSession
    from tests.accounts.account_factories import make_membership
    user = _new_person(space)
    make_membership(user, space)
    RequestSeeder(fresh(space), ns(manager=actor()), {}, {})._check_in(user)
    return PresenceSession.objects.filter(makerspace=space, account=user).exists()


def _reminder_source(space, key):
    from apps.maintenance.incidents.action_notices import SOURCE
    from apps.operations.reminder_sweeper import _source_enabled
    return bool(_source_enabled(fresh(space), SOURCE))


def _bulk_labels(space, key):
    from django.db import transaction
    from django.urls import reverse
    from apps.operations.models import QrPrintBatch
    from tests.return_helpers import make_product
    number = _next(space)
    product = make_product(space, 'd13 r25k label %s' % number, is_consumable=False)
    batch = QrPrintBatch.objects.create(makerspace=space, title='d13 r25k %s' % number)
    # Rolled back: QR management is core, and its case asserts that no audit entry is kept.
    with transaction.atomic():
        response = space._d13_settings_client.post(reverse('qr-print-batch-items-bulk', args=[batch.pk]),
                                                   {'product_ids': [product.pk]}, format='json')
        transaction.set_rollback(True)
    return (response.status_code, response.data.get('added'))


def seed_booked_machine(space):
    from datetime import timedelta
    from django.utils import timezone
    from apps.bookings.models import BookableSpace, Booking
    from tests.census.usage_world_census_D13 import machine
    kind, row = machine(space)
    room = BookableSpace.objects.create(makerspace=space, name='d13 r25k time', kind=BookableSpace.Kind.MACHINE,
                                        machine=row, machine_type=kind)
    now = timezone.now()
    Booking.objects.create(space=room, name='d13', email='d13@example.test', status='confirmed',
                           starts_at=now - timedelta(minutes=30), ends_at=now + timedelta(hours=2))
    space._d13_machine = row


def _busy(space, key):
    from django.utils import timezone
    from apps.presence.public_feed import _busy_ids
    return space._d13_machine.pk in _busy_ids(fresh(space), [space._d13_machine], timezone.now())


CASES = {
    'r25k_walk_in_offer': D((APPS + 'accounts/walk_in_contact.py', 'offer'), ('email',), _walk_in_offer, truthy),
    'r25k_loan_due': D((HR + 'direct_loan_due_views.py', 'DirectLoanDueView.get'),
                       ('feature:inventory.self_checkout',), _loan_due, reached_or_refused,
                       features=('inventory.self_checkout',), seed=seed_borrower),
    'r25k_issue_check_in': D((HR + 'guest_lending.py', 'require_checked_in'), ('membership', 'presence'),
                             _issue_check_in, lambda key, on: 'required' if on else 'ok',
                             modules=('membership', 'presence'), seed=seed_member),
    'r25k_installation': D((APPS + 'integrations/notification_slack_installation.py', 'verify_installation'),
                           ('notifications',), _installation, reached_or_refused, modules=('mattermost',)),
    'r25k_sender_notice': D((APPS + 'integrations/sender_change_notice.py', 'tell_spaces'),
                            ('feature:events.organization_sender',), _sender_notice, lambda key, on: int(on),
                            modules=('events', 'email', 'notifications'), features=('events.organization_sender',)),
    'r25k_stats_key': D((APPS + 'inventory/public_stats_cache.py', '_key'), ('events',), _stats_key, truthy,
                        seed=seed_stats_event),
    'r25k_quiz_offer': D((APPS + 'machines/access_grants.py', 'quiz_offer'), ('membership', QUIZ), _quiz_offer,
                         truthy, modules=('membership', 'machines'), features=('membership.quizzes',),
                         seed=seed_quiz_machine),
    'r25k_outage_on': D((APPS + 'maintenance/repairs/machine_outage_notices.py', '_on'), ('bookings', 'machines'),
                        _outage_on, truthy, modules=('bookings', 'machines')),
    'r25k_my_maintenance': D((APPS + 'maintenance/repairs/views_maintenance.py', 'MyMaintenanceView.get'),
                             ('feature:maintenance.meters',), _my_maintenance, truthy, modules=('machines',),
                             features=('maintenance.meters',), seed=seed_meter),
    'r25k_showcase_check_in': D((APPS + 'operations/management/commands/_showcase_requests.py',
                                 'RequestSeeder._check_in'), ('presence',), _showcase_check_in, truthy,
                                modules=('membership',)),
    'r25k_reminder_source': D((APPS + 'operations/reminder_sweeper.py', '_source_enabled'),
                              ('feature:safety.incidents',), _reminder_source, truthy,
                              modules=('notifications',), features=('safety.incidents',)),
    'r25k_bulk_labels': D((APPS + 'operations/views_qr_batch_bulk.py', 'QrPrintBatchBulkItemsView.post'),
                          ('qr_management',), _bulk_labels, lambda key, on: (201, 1), modules=('qr_print_batches',)),
    'r25k_busy_machine': D((APPS + 'presence/public_feed.py', '_busy_ids'), ('feature:machines.time_booking',),
                           _busy, truthy, modules=('machines', 'bookings'), features=('machines.time_booking',),
                           seed=seed_booked_machine),
    'r25k_issue_demands': D((HR + 'borrower_demands.py', '_demands'), ('membership',), _issue_demands,
                            lambda key, on: 'asked' if on else 'not asked', modules=('membership',), seed=seed_member),
    'r25k_replay_demands': D((HR + 'borrower_demands.py', '_account_checks'), ('membership',), _replay_demands,
                             lambda key, on: {'membership_required'} if on else set(), seed=seed_person),
    'r25k_issue_waiver': D((HR + 'guest_lending.py', 'require_member_waiver'), ('membership',), _issue_waiver,
                           lambda key, on: 'required' if on else 'ok', seed=seed_new_waiver),
    'r25k_public_lending': D((HR + 'public_lending.py', 'lends_in_public'), ('public_inventory', 'feature:loans.enabled'),
                             _lends_in_public, truthy, modules=('public_inventory', 'request_workflow'),
                             features=('loans.enabled',), seed=seed_public_catalogue),
    'r25k_public_giving': D((APPS + 'payments/donations/views_member.py', 'gives_in_public'),
                            ('feature:finance.donations',), _gives_in_public, truthy, features=('finance.donations',),
                            seed=seed_public_catalogue),
}
