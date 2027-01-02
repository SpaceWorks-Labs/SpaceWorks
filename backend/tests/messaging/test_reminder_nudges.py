"""FEAT-MESSAGING nudges (grace ending, payment pending, application waiting) and custom wording at send time."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.models import ReminderRoutingSettings, ReminderWording
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.reminder_kinds import kind_for
from apps.integrations.reminder_nudges import (
    build_application, build_grace, build_payment, discover_applications, discover_grace, discover_payments,
    dispatch_application, dispatch_payment, reminder_sources,
)
from apps.integrations.reminder_wording import apply_wording, sms_text
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest, MembershipTerm
from apps.operations.reminder_registry import registered_sources
from apps.operations.reminder_services import schedule_reminders
from apps.payments.models import Payment
from tests.makerspaces.test_membership_plans import plan
from tests.test_notification_families_f3 import family_world

pytestmark = pytest.mark.django_db


def lifecycle(space):
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.lifecycle_mail"})
    space.save()


def reminder_row(space, source, subject, kind, due_at):
    schedule_reminders(makerspace=space, source=source, subject=subject, kind=kind, due_at=due_at, offsets=(0,))
    from apps.operations.models_reminders import ReminderSchedule
    return ReminderSchedule.objects.get(makerspace=space, source=source, subject=subject)


def test_the_three_nudge_sources_are_registered_and_valid():
    keys = {source.key for source in reminder_sources()}
    assert keys == {"membership.grace_ending", "membership.payment_pending", "membership.application_waiting"}
    assert keys <= {source.key for source in registered_sources()}


def test_payment_pending_waits_for_the_configured_delay_and_follows_live_state():
    space, _, owner, payment = family_world("nudge-pay")
    lifecycle(space)
    now = timezone.now()
    assert list(discover_payments(space, now, 50, None)) == []  # just raised: too early
    Payment.objects.filter(pk=payment.pk).update(created_at=now - timedelta(hours=49))
    subjects = list(discover_payments(space, now, 50, None))
    assert [s.subject for s in subjects] == [str(payment.pk)] and subjects[0].kind == "payment_pending"
    row = reminder_row(space, "membership.payment_pending", str(payment.pk), "payment_pending", subjects[0].due_at)
    assert build_payment(space, row, now, None).event == "payment_due"
    # Switched off per space (0 hours) or paid in the meantime: nothing is built or sent.
    ReminderRoutingSettings.objects.create(makerspace=space, payment_pending_after_hours=0)
    assert list(discover_payments(space, now, 50, None)) == [] and build_payment(space, row, now, None) is None
    ReminderRoutingSettings.objects.update(payment_pending_after_hours=48)
    Payment.objects.filter(pk=payment.pk).update(status="paid_offline")
    assert build_payment(space, row, now, None) is None


def test_payment_pending_dispatch_reserves_one_owner_envelope_once():
    space, manager, owner, payment = family_world("nudge-pay-envelope")
    lifecycle(space)
    now = timezone.now()
    Payment.objects.filter(pk=payment.pk).update(created_at=now - timedelta(hours=49))
    due = list(discover_payments(space, now, 50, None))[0].due_at
    row = reminder_row(space, "membership.payment_pending", str(payment.pk), "payment_pending", due)
    message = build_payment(space, row, now, None)
    dispatch_payment(space, row, message, now, None)
    dispatch_payment(space, row, message, now, None)  # a retry re-reserves the same intent
    envelopes = NotificationEnvelope.objects.filter(makerspace=space, source_kind="reminder.payment_pending")
    assert envelopes.count() == 1 and envelopes.get().recipient_id == owner.pk
    assert kind_for(envelopes.get()) == "payment_pending"
    assert not NotificationEnvelope.objects.filter(recipient=manager, source_kind="reminder.payment_pending").exists()


def test_application_waiting_follows_the_delay_and_the_applications_state():
    space, _, owner, _ = family_world("nudge-app")
    lifecycle(space)
    now = timezone.now()
    application = MembershipRequest.objects.create(makerspace=space, user=owner, kind="request", state="requested")
    MembershipRequest.objects.filter(pk=application.pk).update(created_at=now - timedelta(days=4))
    subjects = list(discover_applications(space, now, 50, None))
    assert [s.subject for s in subjects] == [str(application.pk)]
    row = reminder_row(space, "membership.application_waiting", str(application.pk), "waiting", subjects[0].due_at)
    assert build_application(space, row, now, None).event == "request_pending"
    dispatch_application(space, row, build_application(space, row, now, None), now, None)
    assert NotificationEnvelope.objects.filter(source_kind="reminder.application_waiting", recipient=owner).count() == 1
    MembershipRequest.objects.filter(pk=application.pk).update(state="active")  # decided: no nudge
    assert build_application(space, row, now, None) is None and list(discover_applications(space, now, 50, None)) == []


def test_grace_ending_only_inside_the_last_day_of_a_multi_day_grace():
    space, _, owner, _ = family_world("nudge-grace")
    lifecycle(space)
    now = timezone.now()
    membership = MakerspaceMembership.objects.get(user=owner, makerspace=space)
    p = plan(space)
    p.auto_renew = True
    p.save()
    term = MembershipTerm.objects.create(membership=membership, plan=p, starts_at=now - timedelta(days=40),
                                         ends_at=now - timedelta(days=3), grace_until=now + timedelta(hours=10))
    # A term that was already over when it was stored (an import) is never reminded, so this one is older.
    MembershipTerm.objects.filter(pk=term.pk).update(created_at=now - timedelta(days=40))
    subjects = list(discover_grace(space, now, 50, None))
    assert [s.subject.partition(":")[0] for s in subjects] == [str(term.pk)]
    row = reminder_row(space, "membership.grace_ending", str(term.pk), "grace_ending", subjects[0].due_at)
    assert build_grace(space, row, now, None).event == "grace_started"
    MembershipTerm.objects.filter(pk=term.pk).update(grace_until=now + timedelta(days=2))  # not yet the last day
    assert list(discover_grace(space, now, 50, None)) == [] and build_grace(space, row, now, None) is None
    MembershipTerm.objects.filter(pk=term.pk).update(grace_until=now + timedelta(hours=10))
    ReminderRoutingSettings.objects.create(makerspace=space, grace_ending_enabled=False)
    assert list(discover_grace(space, now, 50, None)) == []


def test_custom_wording_overrides_email_and_short_text_but_never_whatsapp_or_unset_legacy_kinds():
    space, _, owner, payment = family_world("nudge-wording")
    lifecycle(space)
    envelope = NotificationEnvelope.objects.create(
        makerspace=space, feature="members", stream="membership", event="payment_due", audience="requester",
        recipient=owner, source_kind="reminder.payment_pending", source_id=str(payment.pk), dedup_key="wording:1")
    base = {"subject": "S", "text": "T", "html": "<p>T</p>", "link": "/member"}
    # A new kind has its own default copy even before staff write anything.
    default = apply_wording(envelope, "email", base)
    assert space.name in default["subject"] and "9876.54" in default["text"]
    ReminderWording.objects.create(makerspace=space, kind="payment_pending", email_subject="Pay {amount} to {space_name}",
                                   email_body="Dear {first_name}: {amount}", short_text="{space_name} owed {amount}")
    mail = apply_wording(envelope, "email", base)
    assert mail["subject"].startswith("Pay ") and mail["text"].startswith("Dear ") and mail["html"] == ""
    assert apply_wording(envelope, "telegram", base)["text"].endswith("owed " + mail["subject"].split(" ")[1] + " " + "USD") \
        or "owed" in apply_wording(envelope, "telegram", base)["text"]
    assert apply_wording(envelope, "whatsapp", base) == base  # approved template; wording never touches it
    assert "owed" in sms_text(envelope)
    # A legacy kind keeps its reviewed copy until staff write their own.
    legacy = NotificationEnvelope.objects.create(
        makerspace=space, feature="members", stream="membership", event="joined", audience="requester",
        recipient=owner, source_kind="membership.lifecycle", source_id="1", dedup_key="wording:2")
    assert apply_wording(legacy, "email", base) == base and sms_text(legacy) is None
