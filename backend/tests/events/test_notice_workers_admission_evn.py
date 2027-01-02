"""EVT-NOTIFY (decision 1232): caller-less events workers write their notice envelopes under a live admission.

An envelope is a mapped, tenant-encrypted row, so it can only be written under an events admission. A Celery
task has no caller, so it admits itself through ``notice_admission.run_admitted`` (the 583 seam, whose command
``notice_admission.run_admitted`` is already registered in COMMAND_CAPABILITIES). These tests run the REAL task
entry (``.apply`` fires ``task_prerun``, which opens the fresh strict scope a worker really runs in).
"""
import pytest

from apps.encryption.events_admission import EventsAdmissionRequired, strict_scope
from apps.events import attendance_confirmation
from apps.events.models import EventAttendanceReply, EventAttendanceRound
from apps.events.tasks_attendance import send_attendance_round_task
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.collab_helpers import make_member
from tests.events.test_registration_cancel_api import register
from tests.l21a_local.test_attendance_and_reaccept import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def _queued_round(slug):
    space, event, staff = world(slug)
    member = make_member(space, slug + "-m")
    register(event, member)
    # Sent from the Emails tab; whatever the eager on_commit already did, restart from the queued round.
    round_ = attendance_confirmation.send(event, actor=staff, kind="confirmation")
    EventAttendanceRound.objects.filter(pk=round_.pk).update(state="queued", sent=0, finished_at=None)
    NotificationEnvelope.objects.filter(source_kind="events.attendance").delete()
    return space, event, member, round_


def _run_worker(round_):
    result = send_attendance_round_task.apply(args=[round_.pk])
    assert result.successful(), result.traceback
    return result.result


def test_attendance_worker_writes_the_envelope_and_marks_the_round_sent():
    space, event, member, round_ = _queued_round("evn-att")
    assert _run_worker(round_) == 1
    round_.refresh_from_db()
    assert (round_.state, round_.sent) == ("sent", 1)
    envelope = NotificationEnvelope.objects.get(source_kind="events.attendance", recipient=member)
    assert envelope.event == "attendance_confirmation" and envelope.makerspace_id == space.pk
    assert EventAttendanceReply.objects.get(event=event).reminded_at is not None


def test_attendance_worker_is_idempotent_once_the_round_is_sent():
    space, event, member, round_ = _queued_round("evn-att-twice")
    assert _run_worker(round_) == 1
    assert _run_worker(round_) == 0
    assert NotificationEnvelope.objects.filter(source_kind="events.attendance", recipient=member).count() == 1


def test_attendance_worker_sends_nothing_and_claims_nothing_when_the_events_module_is_off():
    space, event, member, round_ = _queued_round("evn-att-off")
    space.enabled_modules = [m for m in space.enabled_modules if m != "events"]
    space.save(update_fields=["enabled_modules"])
    assert _run_worker(round_) == 0
    round_.refresh_from_db()
    assert round_.state == "queued" and round_.sent == 0
    assert not NotificationEnvelope.objects.filter(source_kind="events.attendance").exists()


def test_a_worker_without_the_admission_is_still_refused(monkeypatch):
    """The stubbed twin: take the admission away and the very same worker raises. The fence is not loosened."""
    space, event, member, round_ = _queued_round("evn-att-twin")
    monkeypatch.setattr("apps.events.notice_admission.run_admitted", lambda event, function: function())
    with strict_scope(fresh=True):
        with pytest.raises(EventsAdmissionRequired):
            attendance_confirmation.deliver_round(round_.pk)
    round_.refresh_from_db()
    assert round_.state == "queued"
    assert not NotificationEnvelope.objects.filter(source_kind="events.attendance").exists()


def test_invite_update_worker_writes_the_envelope_for_the_newest_sequence_only():
    from apps.events.registration_invites import UPDATE_SOURCE
    from apps.events.tasks_invites import send_invite_updates_task
    space, event, staff = world("evn-inv")
    member = make_member(space, "evn-inv-m")
    registration = register(event, member)
    sequence = event.calendar_sequence
    stale = send_invite_updates_task.apply(args=[event.pk, sequence + 1])
    assert stale.successful() and stale.result == 0  # an older/other sequence has its own task
    done = send_invite_updates_task.apply(args=[event.pk, sequence])
    assert done.successful() and done.result == 1
    envelope = NotificationEnvelope.objects.get(source_kind=UPDATE_SOURCE, recipient=member)
    assert envelope.event == "registration_updated" and envelope.source_id == f"r{registration.pk}"


def test_invite_update_worker_without_the_admission_is_still_refused(monkeypatch):
    from apps.events.registration_invites import UPDATE_SOURCE, update_envelope
    space, event, staff = world("evn-inv-twin")
    registration = register(event, make_member(space, "evn-inv-twin-m"))
    with strict_scope(fresh=True):
        with pytest.raises(EventsAdmissionRequired):
            update_envelope(registration)
    assert not NotificationEnvelope.objects.filter(source_kind=UPDATE_SOURCE).exists()


def test_legacy_broadcast_channel_task_writes_the_personal_envelope(monkeypatch):
    from apps.events.broadcast_channels import event_broadcast_channels
    from apps.events.services_broadcasts import change, compose
    from tests.events.lane_d_helpers import fixture
    space, actor, user, event, registration = fixture(monkeypatch)
    campaign = compose(event, actor, subject="Hello {{ name }}", body="{{ event_title }}",
                       statuses=["registered"], attendance="any")
    change(campaign, actor, "queue")
    result = event_broadcast_channels.apply(args=[campaign.pk])
    assert result.successful(), result.traceback
    envelope = NotificationEnvelope.objects.get(source_kind="events.broadcast", recipient=user)
    assert envelope.source_id == str(campaign.pk) and envelope.event == "broadcast"


def _due_order(slug, monkeypatch):
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.models import EventOrder
    from apps.makerspaces import platform
    space, event, staff = world(slug)
    space.enabled_features = sorted(set(space.enabled_features) | {"events.orders", "events.ticket_types"})
    space.save(update_fields=["enabled_features"])
    # The reminder is the fallback for a space where L5's `billing.reminders` is off (it is on by default).
    real = platform.feature_enabled
    monkeypatch.setattr(platform, "feature_enabled",
                        lambda space, key: False if key == "billing.reminders" else real(space, key))
    buyer = make_member(space, slug + "-b")
    order = EventOrder.objects.create(makerspace=space, event=event, buyer=buyer, currency="usd")
    EventOrder.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(hours=30))
    return space, order, buyer


def test_order_payment_reminder_pass_writes_the_envelope_and_stamps_the_order(monkeypatch):
    from apps.events.models import EventOrder
    from apps.events.reminders_payments import remind
    space, order, buyer = _due_order("evn-rem", monkeypatch)
    with strict_scope(fresh=True):  # the scope the sweep task runs `remind` in: no caller, no grant
        assert remind(order.pk) is True
    envelope = NotificationEnvelope.objects.get(source_id=str(order.pk), event="order_payment_reminder")
    assert envelope.recipient_id == buyer.pk and envelope.audience == "requester"
    assert EventOrder.objects.get(pk=order.pk).reminded_at is not None


def test_order_payment_reminder_without_the_admission_is_still_refused(monkeypatch):
    from apps.events.reminders_payments import remind
    space, order, buyer = _due_order("evn-rem-twin", monkeypatch)
    monkeypatch.setattr("apps.events.notice_admission.run_admitted", lambda event, function: function())
    with strict_scope(fresh=True):
        with pytest.raises(EventsAdmissionRequired):
            remind(order.pk)
    assert not NotificationEnvelope.objects.filter(event="order_payment_reminder").exists()
