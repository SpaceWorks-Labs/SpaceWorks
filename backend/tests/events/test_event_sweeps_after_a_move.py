"""The guest pass, charge and offer sweeps after a move, and beside a decision a person took meanwhile."""
from datetime import timedelta

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.events import guest_pass_reconcile
from apps.events.models import EventRegistration
from apps.makerspaces.guest_pass_lifecycle import revoke_pass
from apps.makerspaces.models import GuestPass
from apps.tenant_migration.models import TenantImportJob
from tests.events.test_guest_pass_event_changes_f2 import _pass

pytestmark = pytest.mark.django_db(transaction=True)


def _came_now(space):
    now = timezone.now()
    TenantImportJob.objects.create(target_makerspace=space, status=TenantImportJob.Status.COMPLETED,
                                   source_archive_digest="a" * 64, expires_at=now, terminal_at=now)


def _without_pass(row):
    """Setup only: the pass was never made. Rows are guarded, so this uses the purge scope."""
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET LOCAL app.allow_immutable_delete = 'on'")
        cursor.execute("DELETE FROM makerspaces_guestpass WHERE id = %s", [row.pk])


def _with_ids(row, operation_id):
    """The same pass as a move writes it: the ids in its operation are frozen, so it is a new row."""
    _without_pass(row)
    row.pk, row.operation_id, row._state.adding = None, operation_id, True
    row.save(force_insert=True)
    return row


def _staff(slug):
    return User.objects.create_user(username=f"{slug}-staff", email=f"{slug}-staff@example.test")


def test_a_pass_staff_took_back_is_not_issued_again_under_new_ids():
    event, row = _pass("mv-staff")
    row = _with_ids(row, "event-900001-reg-900002")  # ids of the old server
    revoke_pass(_staff("mv-staff"), row, reason="Not welcome")
    assert guest_pass_reconcile.reconcile_space(event.makerspace) == 0
    assert not GuestPass.objects.filter(makerspace=event.makerspace, status__in=GuestPass.LIVE_STATUSES).exists()


def test_nothing_is_issued_for_a_place_from_the_old_server():
    event, row = _pass("mv-old")
    _without_pass(row)
    _came_now(event.makerspace)
    assert guest_pass_reconcile.reconcile_space(event.makerspace) == 0
    assert not GuestPass.objects.filter(makerspace=event.makerspace).exists()


def test_a_missing_pass_of_a_place_made_here_is_still_issued():
    event, row = _pass("mv-here")
    _without_pass(row)
    assert guest_pass_reconcile.reconcile_space(event.makerspace) == 1


def test_a_pass_is_not_judged_by_a_registration_of_another_space():
    event, row = _pass("mv-mine")
    other, _theirs = _pass("mv-other")
    registration = EventRegistration.objects.get(event=other)
    EventRegistration.objects.filter(pk=registration.pk).update(status="cancelled", cancelled_at=timezone.now())
    _without_pass(_theirs)
    row = _with_ids(row, f"event-{other.pk}-reg-{registration.pk}")
    guest_pass_reconcile.reconcile_space(event.makerspace)
    row.refresh_from_db()
    assert row.status in GuestPass.LIVE_STATUSES


def test_a_deposit_is_kept_when_the_person_is_accepted_again_before_the_step_runs():
    from decimal import Decimal

    from apps.events import charge_sweep
    from apps.payments.models import Payment

    event, _row = _pass("mv-deposit")
    place = EventRegistration.objects.get(event=event)
    EventRegistration.objects.filter(pk=place.pk).update(status="cancelled", cancelled_at=timezone.now())
    deposit = Payment.objects.create(
        makerspace=event.makerspace, subject_type="event_deposit", subject_id=place.pk, member=place.member,
        created_by=place.member, amount=Decimal("100.00"), currency="inr")
    steps = dict(charge_sweep.missed_steps(event.makerspace, since=timezone.now() - timedelta(days=1)))
    EventRegistration.objects.filter(pk=place.pk).update(status="registered", cancelled_at=None)
    steps[("event_deposit", place.pk)]()
    deposit.refresh_from_db()
    assert deposit.status == Payment.Status.PENDING
