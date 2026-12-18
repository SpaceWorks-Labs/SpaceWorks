from tests.account_split.sweep_g2_helpers import service_manager
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.db import close_old_connections, connection, connections
from django.utils import timezone
from rest_framework.serializers import ValidationError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.bookings import services, services_bookings
from apps.bookings.exceptions import (
    BookerNamesRequiresAvailability,
    BookingConflict,
    BookingInvalidTransition,
)
from apps.bookings.models import BookableSpace, Booking
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db

def make_makerspace(slug='booking-services'):
    return Makerspace.objects.create(name=slug, slug=slug)


def make_actor(name='booking-manager'):
    return User.objects.create_superuser(username=name, is_superuser=True, role="superadmin")

def make_space(makerspace=None, actor=None, **overrides):
    values = dict(
        makerspace=makerspace or make_makerspace(), actor=actor or service_manager(),
        name='Development Room', kind=BookableSpace.Kind.DEV_ROOM,
        description='', capacity=8, location='', is_public=True,
    )
    values.update(overrides)
    return services.create_space(**values)


def book(space, start=None, **overrides):
    start = start or timezone.now() + timedelta(hours=2)
    values = dict(
        name='Ada Lovelace', email='ada@example.com', phone='123',
        starts_at=start, ends_at=start + timedelta(hours=1), note='',
    )
    values.update(overrides)
    # Worker-thread connections don't share the setup transaction's provisioning,
    # so seed the required persistent tenant write-fence row (idempotent).
    from apps.encryption.models import PiiMakerspaceWriteFence
    PiiMakerspaceWriteFence.objects.get_or_create(makerspace_id=space.makerspace_id)
    return services.create_booking(space, **values)


def direct_booking(space, status=Booking.Status.CONFIRMED, **overrides):
    start = overrides.pop('starts_at', timezone.now() - timedelta(hours=2))
    values = dict(
        space=space, name='Guest', email='guest@example.com', phone='123',
        starts_at=start, ends_at=start + timedelta(hours=1), status=status,
    )
    values.update(overrides)
    return Booking.objects.create(**values)


def assert_error(exc, code):
    response = workflow_exception_handler(exc, {})
    assert response.status_code == 409
    assert response.data == {'detail': str(exc), 'code': code}

def test_space_workflows_allow_only_contract_fields_and_audit():
    makerspace, actor = make_makerspace(), make_actor()
    space = make_space(makerspace, actor, name='  Lab  ')
    assert (space.name, space.created_by, space.is_active) == ('Lab', actor, True)
    updated = services.update_space(
        space, actor=actor, name='Studio', kind=BookableSpace.Kind.OTHER,
        description='Shared', capacity=12, location='L1', is_public=False,
    )
    assert updated.name == 'Studio' and updated.capacity == 12
    for field, value in (
        ('makerspace', make_makerspace('other')), ('created_by', None),
        ('image_key', 'raw/key'), ('public_token', space.public_token),
        ('is_active', False), ('unknown', 'value'),
    ):
        with pytest.raises(ValidationError):
            services.update_space(updated, actor=actor, **{field: value})
    deactivated = services.deactivate_space(updated, actor=actor)
    assert deactivated.is_active is False
    # The superuser fixture itself audits account.platform_authority_granted; only the
    # space workflow's own entries are under test.
    space_audits = AuditLog.objects.exclude(action='account.platform_authority_granted')
    assert list(space_audits.values_list('action', flat=True)) == [
        'booking.space_deactivated', 'booking.space_updated',
        'booking.space_created',
    ]
    assert set(space_audits.values_list('target_type', flat=True)) == {
        'bookings.bookablespace'
    }


def test_public_booker_names_require_public_availability_in_service():
    makerspace = make_makerspace('booking-visibility-service')
    with pytest.raises(BookerNamesRequiresAvailability):
        make_space(
            makerspace=makerspace,
            show_public_availability=False,
            show_public_booker_names=True,
        )
    target = make_space(
        makerspace=makerspace,
        show_public_availability=True,
        show_public_booker_names=True,
    )
    with pytest.raises(BookerNamesRequiresAvailability):
        services.update_space(
            target,
            actor=service_manager(),
            show_public_availability=False,
        )

def test_inactive_space_can_be_reactivated_and_preserves_bookings():
    space, actor = make_space(), make_actor()
    existing = book(space)
    # Decision 1124: a space with upcoming bookings cannot be deactivated, so this booking has already ended.
    ended = timezone.now() - timedelta(days=2)
    Booking.objects.filter(pk=existing.pk).update(starts_at=ended, ends_at=ended + timedelta(hours=1))
    services.deactivate_space(space, actor=actor)
    before = AuditLog.objects.count()
    for operation, code in (
        (lambda: services.update_space(space, actor=actor, name='No'), 'space_inactive'),
        (lambda: services.deactivate_space(space, actor=actor), 'space_already_inactive'),
        (lambda: book(space), 'space_inactive'),
    ):
        with pytest.raises(BookingInvalidTransition) as caught:
            operation()
        assert_error(caught.value, code)
    existing.refresh_from_db()
    assert existing.status == Booking.Status.CONFIRMED
    assert AuditLog.objects.count() == before
    active = services.reactivate_space(space, actor=actor)
    assert active.is_active is True
    entry = AuditLog.objects.get(action="booking.space_reactivated", target_id=str(space.pk))
    assert (entry.actor_id, entry.makerspace_id, entry.meta) == (
        actor.pk, space.makerspace_id, {"old_status": "inactive", "new_status": "active"},
    )
    with pytest.raises(BookingInvalidTransition) as caught:
        services.reactivate_space(space, actor=actor)
    assert_error(caught.value, "space_already_active")
    existing.refresh_from_db()
    assert (existing.status, existing.starts_at, existing.ends_at) == (
        Booking.Status.CONFIRMED, ended, ended + timedelta(hours=1),
    )


def test_booking_normalizes_identity_and_has_pii_free_exact_audit_target():
    space = make_space()
    booking = book(
        space, name='  Ada Lovelace  ', email='  ADA@Example.COM  ',
        phone='  123  ', note='private note',
    )
    log = AuditLog.objects.get(action='booking.created')
    assert (booking.name, booking.email, booking.phone, booking.status) == (
        'Ada Lovelace', 'ada@example.com', '123', Booking.Status.CONFIRMED,
    )
    assert (log.target_type, log.makerspace) == ('bookings.booking', space.makerspace)
    serialized = str(log.meta).lower()
    assert all(value not in serialized for value in ('ada', '123', 'private note'))


def test_overlap_conflict_response_has_no_row_or_audit_and_adjacency_works():
    space = make_space()
    start = timezone.now() + timedelta(hours=2)
    first = book(space, start)
    before = AuditLog.objects.count()
    with pytest.raises(BookingConflict) as caught:
        book(space, start + timedelta(minutes=30))
    assert_error(caught.value, 'booking_conflict')
    assert Booking.objects.filter(space=space).count() == 1
    assert AuditLog.objects.count() == before
    adjacent = book(space, first.ends_at)
    for starts_at, ends_at in (
        (start + timedelta(minutes=10), start + timedelta(minutes=40)),
        (start, first.ends_at),
        (start - timedelta(minutes=10), first.ends_at + timedelta(minutes=10)),
    ):
        with pytest.raises(BookingConflict):
            book(space, starts_at, ends_at=ends_at)
    assert adjacent.status == Booking.Status.CONFIRMED

def test_terminal_rows_do_not_block_interval_reuse():
    start = timezone.now() + timedelta(hours=2)
    for index, status in enumerate(
        (Booking.Status.CANCELLED, Booking.Status.COMPLETED, Booking.Status.NO_SHOW)
    ):
        space = make_space(make_makerspace(f'terminal-{index}'))
        direct_booking(space, status, starts_at=start, ends_at=start + timedelta(hours=1))
        assert book(space, start).status == Booking.Status.CONFIRMED


@pytest.mark.django_db(transaction=True)
def test_postgres_concurrent_overlap_has_one_winner_and_spaces_are_independent(monkeypatch):
    space = make_space()
    start = timezone.now() + timedelta(hours=2)
    gate = Barrier(2)
    def race(target):
        close_old_connections(); gate.wait(timeout=15)
        try:
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
            book(BookableSpace.objects.get(pk=target.pk), start)
            return 'created'
        except BookingConflict:
            return 'conflict'
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(race, (space, space), timeout=30)) == ['conflict', 'created']
    assert Booking.objects.filter(space=space).count() == 1

    spaces = (make_space(make_makerspace('parallel-a')), make_space(make_makerspace('parallel-b')))
    original_record, audit_gate = services.audit.record, Barrier(2)
    def synchronized_audit(*args, **kwargs):
        audit_gate.wait(timeout=5)
        return original_record(*args, **kwargs)
    monkeypatch.setattr(services.audit, 'record', synchronized_audit)
    gate = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(race, spaces, timeout=30)) == ['created', 'created']

@pytest.mark.django_db(transaction=True)
def test_deactivation_and_create_serialize_on_the_space():
    space, actor, gate = make_space(), make_actor(), Barrier(2)
    def run(operation):
        close_old_connections()
        try:
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
            gate.wait(timeout=15)
            target = BookableSpace.objects.get(pk=space.pk)
            if operation == 'deactivate':
                services.deactivate_space(target, actor=actor)
            else:
                book(target)
            return 'created' if operation == 'create' else 'deactivated'
        except BookingInvalidTransition:
            return 'inactive'
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(run, ('deactivate', 'create'), timeout=30))
    space.refresh_from_db()
    assert space.is_active is False
    assert outcomes in (['deactivated', 'inactive'], ['deactivated', 'created'])
    assert Booking.objects.filter(space=space).count() == (outcomes[1] == 'created')

def test_frozen_clock_booking_and_lifecycle_boundaries(monkeypatch):
    now = timezone.now()
    current = [now]
    monkeypatch.setattr(services_bookings.timezone, 'now', lambda: current[0])
    space = make_space()
    before = AuditLog.objects.count()
    with pytest.raises(ValidationError):
        book(space, now - timedelta(minutes=1), ends_at=now)
    assert not Booking.objects.filter(space=space).exists()
    assert AuditLog.objects.count() == before
    allowed = book(
        space,
        now + timedelta(minutes=60),
        ends_at=now + timedelta(minutes=90),
    )
    assert allowed.starts_at == now + timedelta(minutes=60)

    for operation in (services.complete_booking, services.mark_no_show):
        row = direct_booking(space, ends_at=now + timedelta(hours=1))
        current[0] = row.ends_at - timedelta(microseconds=1)
        with pytest.raises(BookingInvalidTransition):
            operation(row, actor=service_manager())
        current[0] = row.ends_at
        result = operation(row, actor=service_manager())
        expected = Booking.Status.COMPLETED if operation is services.complete_booking else Booking.Status.NO_SHOW
        assert result.status == expected


def test_lifecycle_transitions_audit_and_terminal_states_are_exact_conflicts():
    space, actor = make_space(), make_actor()
    rows = [
        direct_booking(space, starts_at=timezone.now() - timedelta(hours=2))
        for _ in range(3)
    ]
    terminal = (
        services.cancel_booking(rows[0], actor=actor),
        services.complete_booking(rows[1], actor=actor),
        services.mark_no_show(rows[2], actor=actor),
    )
    assert [row.status for row in terminal] == ['cancelled', 'completed', 'no_show']
    assert {'booking.cancelled', 'booking.completed', 'booking.no_show_marked'} <= set(
        AuditLog.objects.values_list('action', flat=True)
    )
    before = AuditLog.objects.count()
    for row in terminal:
        for operation in (services.cancel_booking, services.complete_booking, services.mark_no_show):
            with pytest.raises(BookingInvalidTransition) as caught:
                operation(row, actor=actor)
            assert_error(caught.value, 'booking_status_conflict')
    assert AuditLog.objects.count() == before


def test_lifecycle_locks_space_before_booking_and_revalidates_stale_rows():
    space = make_space()
    row = direct_booking(space)
    locks = []
    def capture(execute, sql, params, many, context):
        if 'FOR UPDATE' in sql:
            locks.append(sql)
        return execute(sql, params, many, context)
    with connection.execute_wrapper(capture):
        services.cancel_booking(row, actor=service_manager())
    assert 'bookings_bookablespace' in locks[0]
    booking_lock = next(index for index, sql in enumerate(locks) if 'FROM "bookings_booking"' in sql)
    assert booking_lock > 0
    stale = direct_booking(space)
    Booking.objects.filter(pk=stale.pk).update(status=Booking.Status.COMPLETED)
    with pytest.raises(BookingInvalidTransition):
        services.cancel_booking(stale, actor=service_manager())


@pytest.mark.parametrize('operation', [
    'create_space', 'update_space', 'deactivate_space', 'create_booking',
    'cancel_booking', 'complete_booking', 'mark_no_show',
])
def test_mocked_audit_failure_rolls_back_every_mutation(monkeypatch, operation):
    makerspace, actor = make_makerspace(), make_actor()
    space = make_space(makerspace, actor)
    row = direct_booking(space)
    before = (BookableSpace.objects.count(), Booking.objects.count())
    calls = {
        'create_space': lambda: make_space(makerspace, actor, name='New'),
        'update_space': lambda: services.update_space(space, actor=actor, name='Changed'),
        'deactivate_space': lambda: services.deactivate_space(space, actor=actor),
        'create_booking': lambda: book(space),
        'cancel_booking': lambda: services.cancel_booking(row, actor=actor),
        'complete_booking': lambda: services.complete_booking(row, actor=actor),
        'mark_no_show': lambda: services.mark_no_show(row, actor=actor),
    }
    monkeypatch.setattr(services.audit, 'record', lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
    with pytest.raises(RuntimeError):
        calls[operation]()
    space.refresh_from_db(); row.refresh_from_db()
    assert (BookableSpace.objects.count(), Booking.objects.count()) == before
    assert (space.name, space.is_active, row.status) == (
        'Development Room', True, 'confirmed',
    )


def test_bookings_have_dedicated_quota_counter():
    from apps.makerspaces import limits
    assert all(
        'bookings' in mapping
        for mapping in (
            limits.KNOWN_LIMIT_KEYS,
            limits.RESOURCE_LABELS,
            limits._COUNTERS,
        )
    )
