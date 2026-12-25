"""COMP-1 (decision 976): the seven operational notice events -- real writers, exact recipients, refusals, defaults."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_catalog import FEATURE_EVENTS, is_notification_enabled
from apps.integrations.notification_sources import source_eligible
from apps.machines import downtime, low_stock
from apps.machines.models import MachineConsumablePool, SupervisedParticipant, SupervisedSession
from apps.maintenance import work_orders
from apps.maintenance.models import WorkOrder
from apps.makerspaces.models import DayPassProduct
from apps.operations.models import StockTransfer
from apps.operations.notice_wiring_sweeps import run_warranty_notices
from apps.warranty.models import Warranty
from tests.comp1.world import FEATURES, world
from tests.fixed_roles.helpers import staff_account

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications]
NEW = {"stock": {"consumable_low", "warranty_expiring", "stock_transfer"},
       "maintenance": {"work_order_assigned", "machine_downtime", "incident_action_assigned", "incident_action_due"}, "certifications": {"supervised_session"},
       "members": {"day_pass_sold"}}


def _rows(space, event):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event)


def _pool(space, machine, remaining=100):
    return MachineConsumablePool.objects.create(makerspace=space, machine=machine, material="PLA", initial_grams=1000,
                                                remaining_grams=remaining, low_threshold_grams=200)


def test_events_are_catalogued_inbox_only_by_default_and_never_external_until_a_space_opts_in():
    space, *_ = world("comp1-defaults")
    for family, events in NEW.items():
        assert events <= set(FEATURE_EVENTS[family])
        assert is_notification_enabled(space, family, "in_app") is True
        assert all(is_notification_enabled(space, family, channel) is False
                   for channel in ("email", "sms", "whatsapp", "telegram", "slack", "webhook"))


def test_consumable_low_tells_stock_staff_once_even_with_to_buy_off_and_a_refill_drops_it():
    space, _kind, machine, sm, member = world("comp1-pool", FEATURES - {"machines.tobuy", "inventory.tobuy"})
    pool = _pool(space, machine)
    low_stock.maybe_flag_low_stock(sm, pool)
    low_stock.maybe_flag_low_stock(sm, pool)
    rows = _rows(space, "consumable_low")
    assert set(rows.values_list("recipient_id", flat=True)) == {sm.pk} and rows.count() == 1
    envelope = rows.get()
    assert envelope.audience == "staff" and envelope.source_kind == "machines.consumable_low"
    assert source_eligible(envelope)
    MachineConsumablePool.objects.filter(pk=pool.pk).update(remaining_grams=900)
    assert not source_eligible(envelope)  # refilled before delivery: the stale intent is dropped
    healthy = _pool(space, machine, remaining=900)
    low_stock.maybe_flag_low_stock(sm, healthy)
    assert not _rows(space, "consumable_low").filter(source_id=str(healthy.pk)).exists()
    assert member.pk not in set(_rows(space, "consumable_low").values_list("recipient_id", flat=True))


def test_warranty_expiring_is_announced_once_per_expiry_date_and_only_for_the_hosts_capability():
    space, _kind, machine, sm, _member = world("comp1-warranty")
    today = timezone.now().date()
    Warranty.objects.create(makerspace=space, machine=machine, warranty_expires_on=today + timedelta(days=10))
    run_warranty_notices()
    run_warranty_notices()
    rows = _rows(space, "warranty_expiring")
    assert rows.count() == 1 and rows.get().recipient_id == sm.pk and source_eligible(rows.get())
    Warranty.objects.filter(machine=machine).update(warranty_expires_on=today + timedelta(days=90))
    assert not source_eligible(rows.get())
    far, _k, far_machine, *_ = world("comp1-warranty-far")
    Warranty.objects.create(makerspace=far, machine=far_machine, warranty_expires_on=today + timedelta(days=90))
    off, _k2, off_machine, *_ = world("comp1-warranty-off", FEATURES - {"machines.warranty"})
    Warranty.objects.create(makerspace=off, machine=off_machine, warranty_expires_on=today + timedelta(days=5))
    run_warranty_notices()
    assert not _rows(far, "warranty_expiring").exists() and not _rows(off, "warranty_expiring").exists()


def test_stock_transfer_tells_the_receiving_spaces_staff_only():
    sender, _k, _m, sender_sm, _x = world("comp1-xfer-from")
    receiver, _k2, _m2, receiver_sm, _y = world("comp1-xfer-to")
    transfer = StockTransfer.objects.create(makerspace=sender, source_makerspace=sender, destination_makerspace=receiver,
                                            created_by=sender_sm, reason="Share", applied_at=timezone.now())
    rows = _rows(receiver, "stock_transfer")
    assert set(rows.values_list("recipient_id", flat=True)) == {receiver_sm.pk}
    assert not _rows(sender, "stock_transfer").exists()
    assert source_eligible(rows.get())
    StockTransfer.objects.filter(pk=transfer.pk).update(status="cancelled")
    assert not source_eligible(rows.get())


def test_work_order_assignment_tells_only_the_assignee_and_opening_one_for_yourself_tells_nobody():
    space, _kind, machine, sm, _member = world("comp1-wo")
    tech = staff_account(space, "comp1-wo-tech", "technician")
    WorkOrder.objects.create(makerspace=space, subject_type="machine", machine=machine, title="Mine",
                             assignee=sm, created_by=sm)
    assert not _rows(space, "work_order_assigned").exists()
    order = WorkOrder.objects.create(makerspace=space, subject_type="machine", machine=machine, title="Swap tube")
    work_orders.assign(sm, order, tech)
    envelope = _rows(space, "work_order_assigned").get()
    assert envelope.recipient_id == tech.pk and envelope.audience == "requester"
    assert source_eligible(envelope)
    work_orders.assign(sm, order, tech)  # a no-op reassignment adds nothing
    assert _rows(space, "work_order_assigned").count() == 1
    work_orders.assign(sm, order, sm)  # reassigned away: the earlier intent no longer matches
    assert not source_eligible(envelope)


def test_machine_downtime_tells_machine_staff_when_a_period_opens_not_when_it_closes():
    space, _kind, machine, sm, member = world("comp1-down")
    with transaction.atomic():
        downtime.track(machine, "idle", "maintenance", actor=sm, reason="Belt")
    rows = _rows(space, "machine_downtime")
    recipients = set(rows.values_list("recipient_id", flat=True))
    assert recipients == {sm.pk} and member.pk not in recipients
    assert source_eligible(rows.get())
    with transaction.atomic():
        downtime.track(machine, "maintenance", "idle", actor=sm)
    assert _rows(space, "machine_downtime").count() == 1


def test_supervised_session_tells_only_the_added_supervisee_and_not_after_removal():
    space, _kind, machine, sm, _member = world("comp1-sup")
    session = SupervisedSession.objects.create(makerspace=space, machine=machine, instructor=sm,
                                               opened_at=timezone.now())
    guest = User.objects.create_user(username="comp1-supervisee", email="s@example.test", password="x")
    row = SupervisedParticipant.objects.create(session=session, user=guest, added_by=sm, added_at=timezone.now())
    envelope = _rows(space, "supervised_session").get()
    assert envelope.recipient_id == guest.pk and envelope.audience == "requester"
    assert source_eligible(envelope)
    SupervisedParticipant.objects.filter(pk=row.pk).update(removed_at=timezone.now())
    assert not source_eligible(envelope)


def test_day_pass_sold_tells_staff_without_naming_the_holder_and_a_revoked_pass_is_dropped():
    from apps.makerspaces.guest_pass_day import sell_day_pass
    from apps.makerspaces.models import GuestPass
    from tests.makerspaces.test_guest_passes import _space

    space = _space("comp1-daypass")
    staff = staff_account(space, "comp1-dp-sm", "space_manager")
    holder = User.objects.create_user(username="comp1-holder", email="h@example.test", password="x",
                                      email_verified_at=timezone.now())
    product = DayPassProduct.objects.create(makerspace=space, name="Day", amount=Decimal("0"))
    row, _payment = sell_day_pass(staff, space, holder, product)
    envelope = _rows(space, "day_pass_sold").get()
    assert envelope.recipient_id == staff.pk and envelope.audience == "staff"
    assert "comp1-holder" not in (envelope.message_body or "")
    assert source_eligible(envelope)
    assert _rows(space, "day_pass_sold").count() == 1
    GuestPass.objects.filter(pk=row.pk).update(status="revoked")
    assert not source_eligible(envelope)
