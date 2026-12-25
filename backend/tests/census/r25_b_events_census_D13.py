"""Round 22, lane B (`r25b`): `apps/events` readers.

Same contract as rounds 15-21 (the REAL reader runs on / off / restored). Where an earlier unconditional guard of the same
reader answers first while the key is off, the pair is listed in `SHADOW_PAIRS` (the platform reads that guard as off).
Django is imported lazily.
"""
from tests.census.r18_extra_census_D13 import seed_registration
from tests.census.r18_support_census_D13 import (
    APPS, actor, branch, event_row, fresh, gated, made_event, member_row, ns, queried, seed_member, space_case,
    value_case,
)

EV = APPS + 'events/'


def _ensure_children(space, parent, children):
    """The harness restores only the feature the case toggles; a child pruned with it is given back here (raw state)."""
    from apps.makerspaces.models import Makerspace
    row = Makerspace.objects.get(pk=space.pk)
    stored = set(row.enabled_features or [])
    if parent in stored and set(children) - stored:
        Makerspace.objects.filter(pk=row.pk).update(enabled_features=sorted(stored | set(children)))


def _calendar_maintenance(space, key):
    from apps.events.calendar_feed_combined import _maintenance
    from apps.maintenance.models import MaintenanceSchedule
    _ensure_children(space, 'machines.maintenance', ('maintenance.calendar_feed',))
    return queried(lambda: _maintenance(fresh(space), actor()), MaintenanceSchedule._meta.db_table)


def _equipment_public(space, key):
    from apps.events.equipment_desk import member_equipment
    return gated(lambda: member_equipment(space._d13_member.user, fresh(space), space._d13_registration.pk), key)


def seed_posting(space):
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.contributions.models_roles import EventRolePosting
    seed_member(space)
    event = made_event(space) or space._d13_event
    now = timezone.now()
    space._d13_r25b_posting = EventRolePosting.objects.create(
        event=event, makerspace=space, role='volunteer', title='d13 r25b', visibility='members', state='open',
        opens_at=now - timedelta(hours=1), closes_at=now + timedelta(days=1))


def _role_audience(space, key):
    from apps.events.contributions.audience_adapter import require_role_audience
    posting = space._d13_r25b_posting
    return branch(lambda: require_role_audience(actor_id=space._d13_member.user.pk, event_id=posting.event_id,
                                                posting_id=posting.pk))


def seed_transfer(space):
    from datetime import timedelta
    from django.utils import timezone
    from tests.events.checkin_helpers import make_event, register
    from apps.events.models import EventTicketTransfer
    from apps.events.transfers import token_digest
    seed_member(space)
    event = make_event(space, registration_audience='members')
    registration = register(event, space._d13_member.user)
    space._d13_event, space._d13_registration = event, registration
    space._d13_r25b_token = 'd13-r25b-token-%s' % space.pk
    space._d13_r25b_transfer = EventTicketTransfer.objects.create(
        makerspace=space, registration=registration, from_member=space._d13_member.user, to_email='d13@example.test',
        token_digest=token_digest(space._d13_r25b_token), expires_at=timezone.now() + timedelta(days=1))


def _raised(function):
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - the exception class is the answer
        return type(exc).__name__
    return 'ok'


def _transfer_accept(space, key):
    from unittest import mock
    from apps.events import transfers
    with mock.patch.object(transfers, '_accept', return_value='accepted'):
        try:
            return transfers.accept(space._d13_r25b_token, user=space._d13_member.user)
        except Exception as exc:  # noqa: BLE001
            return type(exc).__name__


def _preflight(space, key):
    from types import SimpleNamespace
    from apps.events.models import Event
    from apps.events.services_preflight import preflight
    from unittest import mock
    from apps.events import transfer_window
    function = SimpleNamespace(**{'__module__': 'apps.events.transfers', '__name__': '_accept'})
    values = {'actor': space._d13_member.user, 'registration': space._d13_registration,
              'transfer_id': space._d13_r25b_transfer.pk, 'transfer_token_digest': space._d13_r25b_transfer.token_digest}
    with mock.patch.object(transfer_window, 'transfer_window_open', return_value=True):
        return _raised(lambda: preflight(function, values, Event.objects.get(pk=space._d13_event.pk)))


def seed_order_world(space):
    seed_member(space)
    made_event(space)


def _remind(space, key):
    from unittest import mock
    from apps.events.models import Event, EventOrder
    from apps.events.reminders_payments import remind
    order = EventOrder.objects.create(makerspace=space, event=Event.objects.get(pk=space._d13_event.pk),
                                      buyer=space._d13_member.user, currency='usd')
    with mock.patch('apps.events.notices_r2_l6.order_notice') as notice:
        remind(order.pk)
    return bool(notice.called)


def _order_notice_is_current(space, key):
    from apps.events.models import EventOrder
    from apps.events.notices_r2_l6 import _current
    order = ns(makerspace=fresh(space), status=EventOrder.Status.PENDING)
    return _current(order, 'order_payment_reminder')


SHADOW_PAIRS = (('r25b_equipment_public', 'public_inventory'),)

CASES = {
    'r25b_calendar_maintenance': value_case(
        EV + 'calendar_feed_combined.py', '_maintenance', ('feature:machines.maintenance',), _calendar_maintenance,
        lambda key, on: 'reached' if on else 'refused', modules=('machines', 'maintenance'),
        features=('machines.maintenance', 'maintenance.calendar_feed')),
    'r25b_equipment_public': space_case(EV + 'equipment_desk.py', 'member_equipment', ('public_inventory',),
                                        _equipment_public, modules=('events', 'request_workflow'),
                                        features=('loans.enabled',), seed=seed_registration),
    'r25b_role_audience': value_case(EV + 'contributions/audience_adapter.py', 'require_role_audience', ('membership',),
                                     _role_audience, lambda key, on: 'ok' if on else 'raised',
                                     modules=('events', 'membership'), features=('events.volunteering',),
                                     seed=seed_posting),
    'r25b_transfer_accept': value_case(EV + 'transfers.py', 'accept', ('membership',), _transfer_accept,
                                       lambda key, on: 'accepted' if on else 'MemberPresenceRequired',
                                       modules=('events', 'membership'), seed=seed_transfer),
    'r25b_preflight_transfer': value_case(EV + 'services_preflight.py', 'preflight', ('membership',), _preflight,
                                          lambda key, on: 'ok' if on else 'MemberPresenceRequired',
                                          modules=('events', 'membership'), features=('events.transfers',),
                                          seed=seed_transfer),
    'r25b_order_reminder': value_case(EV + 'reminders_payments.py', 'remind.stamp_and_emit',
                                      ('feature:billing.reminders',), _remind, lambda key, on: not on,
                                      modules=('events',), features=('events.orders', 'billing.reminders'),
                                      seed=seed_order_world),
    'r25b_order_notice_current': value_case(EV + 'notices_r2_l6.py', '_current', ('feature:billing.reminders',),
                                            _order_notice_is_current, lambda key, on: not on,
                                            modules=('events',), features=('events.orders', 'billing.reminders')),
}
