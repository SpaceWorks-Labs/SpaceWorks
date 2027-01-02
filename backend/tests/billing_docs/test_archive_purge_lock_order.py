"""Archive and purge take every row before the document mail that hangs on it.

On PostgreSQL the suite's lock order recorder judges each test when it ends; SQLite proves the rest.
"""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking
from apps.core.lock_order import lock_makerspace
from apps.hardware_requests.models import HardwareRequest
from apps.integrations.document_email_state import initialize
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.models_document_email import DocumentEmailIntent
from apps.machines.models import Machine, MachineConsumablePool, MachineServiceRequest, MachineType, ServiceQueue
from apps.makerspaces import lifecycle
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_purge_collectors_single_model import lock_booking_parents, lock_booking_rows
from apps.makerspaces.purge_row_locks import lock_tenant_child_rows
from apps.payments.documents import issue_bill
from apps.payments.models import Payment
from apps.procurement.models import ToBuyItem
from apps.space_controls import held_notices
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = pytest.mark.django_db(transaction=True)
MANY = 40


@pytest.fixture
def waiting(lane, payment):
    """Three document mails that wait, among more notices than a short result holds."""
    values = {field: getattr(payment, field) for field in ("makerspace", "member", "subject_type", "amount", "currency",
                                                           "provider", "created_by", "due_at")}
    loans = [HardwareRequest.objects.create(makerspace=lane.space, requester=payment.member, status="accepted",
                                            requester_username=payment.member.username) for _ in range(2)]
    payments = [payment, *(Payment.objects.create(subject_id=loan.pk, **values) for loan in loans)]
    with patch("apps.payments.notifications_p2.direct_mail_unless_routed"):
        documents = [issue_bill(row, actor=lane.manager) for row in payments]
    for document in documents:
        initialize(document)
    for n in range(MANY):
        envelope = NotificationEnvelope.objects.create(
            makerspace=lane.space, feature="hardware", stream="hardware", event="return_reminder", audience="requester",
            recipient=payment.member, source_kind="test.notice", source_id=str(n), dedup_key=f"lock-order:{n}")
        NotificationDelivery.objects.create(makerspace=lane.space, envelope=envelope, channel="in_app", target_key="t",
                                            provider="in_app")
    NotificationEnvelope.objects.filter(makerspace=lane.space).update(processed_at=None)
    DocumentEmailIntent.objects.filter(makerspace=lane.space).update(state="initial_pending")
    assert DocumentEmailIntent.objects.filter(makerspace=lane.space).count() == 3
    return documents


@pytest.fixture
def workshop(lane, payment):
    kind = MachineType.objects.create(makerspace=lane.space, slug="lock-order", name="Laser")
    machine = Machine.objects.create(makerspace=lane.space, machine_type=kind, name="Laser A")
    pool = MachineConsumablePool.objects.create(makerspace=lane.space, machine=machine, material="PLA",
                                                initial_grams=100, remaining_grams=100)
    queue = ServiceQueue.objects.create(makerspace=lane.space, machine_type=kind, name="Laser queue")
    job = MachineServiceRequest.objects.create(
        makerspace=lane.space, queue=queue, requester=payment.member, requester_name="Owner", title="Job")
    item = ToBuyItem.objects.create(makerspace=lane.space, name="Spool", kind=ToBuyItem.Kind.PRINTING, source_pool=pool,
                                    resulting_machine=machine, created_by=lane.manager)
    room = BookableSpace.objects.create(makerspace=lane.space, name="Laser time", machine=machine, machine_type=kind)
    return machine, pool, job, item, room


@pytest.fixture
def moved_booking(workshop):
    """A cancelled booking and the one that replaces it."""
    start = timezone.now() + timedelta(days=2)
    values = dict(space=workshop[-1], name="Member", email="member@example.test", ends_at=start + timedelta(hours=1))
    first = Booking.objects.create(starts_at=start, status="cancelled", **values)
    return first, Booking.objects.create(starts_at=start, replaces=first, **values)


def _rows_updated(*models):
    """The row count of each later UPDATE of these tables."""
    counts = []

    def watch(execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if sql.startswith("UPDATE") and any(model._meta.db_table in sql for model in models):
            counts.append(context["cursor"].rowcount)
        return result

    return counts, connection.execute_wrapper(watch)


def test_the_purge_clears_the_link_of_a_moved_booking_while_it_takes_the_rows(lane, moved_booking):
    first, second = moved_booking
    with transaction.atomic():
        lock_booking_rows(lane.space)
        late, watch = _rows_updated(Booking)
        with watch:
            first.delete()
    assert late and set(late) == {0}
    second.refresh_from_db()
    assert second.replaces_id is None


def test_archiving_holds_every_waiting_notice_before_the_first_document_mail(lane, waiting):
    seen = []
    original = held_notices._close_document

    def close(envelope, now):
        seen.append(envelope.pk)
        return original(envelope, now)

    root = superadmin()
    with patch.object(held_notices, "_close_document", close), transaction.atomic():
        space = lock_makerspace(lane.space.pk, role="lock_only")  # as archiving does: the privacy fence, then the space
        held_notices.cancel_held_notices(space, root)
    assert len(seen) == 3
    assert set(DocumentEmailIntent.objects.filter(makerspace=space).values_list("state", "reason")) == {
        ("skipped_permanent", "space_archived")}
    assert not NotificationEnvelope.objects.filter(makerspace=space, processed_at__isnull=True).exists()


def test_the_purge_clears_links_while_it_takes_the_rows_and_not_later(lane, workshop):
    machine, pool, job, item, room = workshop
    shared = MachineType.objects.create(slug="lock-order-shared", name="Shared", is_builtin=True)
    other = ToBuyItem.objects.create(makerspace=Makerspace.objects.create(name="Other", slug="lock-order-other"),
                                     name="Kept", kind=ToBuyItem.Kind.PRINTING, machine_type=shared)
    with transaction.atomic():
        lock_booking_parents(lane.space)  # the purge holds the rooms before the machines
        with CaptureQueriesContext(connection) as taken:
            lock_tenant_child_rows(lane.space)
        read = [next((table for table in (MachineServiceRequest, ServiceQueue, ToBuyItem)
                      if query["sql"].startswith(f'SELECT "{table._meta.db_table}"')), None) for query in taken]
        assert [table for table in read if table][:3] == [ToBuyItem, MachineServiceRequest, ServiceQueue]
        late, watch = _rows_updated(ToBuyItem, BookableSpace)
        with watch:
            job.delete()
            pool.delete()
            machine.delete()
    assert late and set(late) == {0}  # Django still asks, but no row is left to lock
    item.refresh_from_db(), room.refresh_from_db(), other.refresh_from_db()
    assert (item.source_pool_id, item.resulting_machine_id, room.machine_id, room.machine_type_id) == (None,) * 4
    assert item.created_by_id == lane.manager.pk  # a person is not part of the purge
    assert other.machine_type_id == shared.pk


@pytest.mark.skipif(connection.vendor != "postgresql", reason="The purge suspends PostgreSQL triggers.")
def test_archiving_and_purging_a_space_with_waiting_document_mail(lane, waiting, moved_booking, monkeypatch):
    monkeypatch.setattr(lifecycle, "_delete_storage_keys", lambda _keys: None)
    monkeypatch.setattr(lifecycle, "_delete_public_image_keys", lambda _keys: None)
    root = superadmin()
    Payment.objects.filter(makerspace=lane.space).update(status=Payment.Status.CANCELED)
    lifecycle.archive(lane.space, root)
    lane.space.refresh_from_db()
    assert lane.space.archived_at <= timezone.now()
    lifecycle.purge(lane.space, root)
    assert not Makerspace.objects.filter(pk=lane.space.pk).exists()
    assert not DocumentEmailIntent.objects.filter(makerspace_id=lane.space.pk).exists()
