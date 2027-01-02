"""Regressions for term charges and scheduled profile and guest notices."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone, translation

from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces import membership_renewals, notifications_guest_passes, notifications_profile_open
from apps.makerspaces.membership_term_charges import raise_term_start
from apps.makerspaces.models import AccountProfile, GuestPass, Makerspace
from apps.makerspaces.module_install import install_module
from apps.payments.models import Payment
from tests.makerspaces.l4_helpers import member, space_with_manager
from tests.makerspaces.test_plan_payment_modes_960 import setup as term_setup
from tests.return_helpers import authenticated_client, make_space, make_user


@pytest.mark.django_db
def test_term_charge_propagates_an_integrity_error_without_an_existing_charge(monkeypatch):
    _, manager, _, _, term = term_setup("term-integrity", "hand_only")
    failure = IntegrityError("unrelated constraint failure")
    monkeypatch.setattr("apps.payments.services.create_payment", Mock(side_effect=failure))

    with pytest.raises(IntegrityError) as raised:
        raise_term_start(manager, term)

    assert raised.value is failure
    assert not Payment.objects.filter(subject_type="membership_term_start", subject_id=term.pk).exists()


def test_renewal_failure_logs_the_traceback_and_records_backoff(monkeypatch, caplog):
    failure = RuntimeError("renewal failed")
    monkeypatch.setattr(membership_renewals, "_process", Mock(side_effect=failure))
    backoff = Mock()
    monkeypatch.setattr(membership_renewals, "_record_renewal_backoff", backoff)
    now, counts = timezone.now(), {"failed": 0}

    membership_renewals._run_one(17, now, counts)

    record, = [row for row in caplog.records if row.message == "membership_renewal_failed"]
    assert record.exc_info and record.exc_info[1] is failure
    assert counts == {"failed": 1}
    backoff.assert_called_once_with(17, now)


@pytest.mark.django_db
def test_checkout_scheduling_failure_logs_the_traceback_and_keeps_the_term_charge(monkeypatch, caplog):
    _, manager, _, _, term = term_setup("term-checkout-log", "online_or_hand")
    monkeypatch.setattr("apps.payments.availability.online_payments_enabled", lambda *_: True)
    failure = RuntimeError("scheduling failed")
    monkeypatch.setattr("apps.makerspaces.membership_payments._schedule_checkout", Mock(side_effect=failure))

    payment = raise_term_start(manager, term)

    record, = [row for row in caplog.records if row.message == "membership_term_checkout_schedule_failed"]
    assert record.exc_info and record.exc_info[1] is failure
    assert Payment.objects.filter(pk=payment.pk, status="pending").exists()


@pytest.mark.django_db
@pytest.mark.parametrize("route", ["admin-makerspace", "admin-api-settings"])
def test_settings_reject_default_loan_days_above_policy_limit(route):
    space, manager = space_with_manager(f"loan-limit-{route}")
    client = authenticated_client(manager)
    url = reverse(route, args=[space.pk])

    refused = client.patch(url, {"default_loan_days": 4_000_000}, format="json")
    assert refused.status_code == 400, refused.data
    assert refused.data["default_loan_days"][0].code == "max_value"
    space.refresh_from_db()
    assert space.default_loan_days == 7

    accepted = client.patch(url, {"default_loan_days": 365}, format="json")
    assert accepted.status_code == 200, accepted.data
    space.refresh_from_db()
    assert space.default_loan_days == 365


@pytest.mark.parametrize(("days", "code"), [(0, "min_value"), (366, "max_value")])
def test_control_model_validation_uses_the_loan_policy_bounds(days, code):
    with pytest.raises(ValidationError) as raised:
        Makerspace(default_loan_days=days).clean()

    error, = raised.value.error_dict["default_loan_days"]
    assert error.code == code


@pytest.mark.django_db
def test_guest_expiry_sweep_reaches_passes_after_already_notified_rows(monkeypatch):
    space = make_space("guest-expiry-batch")
    holder = make_user("guest-expiry-holder")
    now = timezone.now()
    ends_at = now + timedelta(minutes=30)
    passes = GuestPass.objects.bulk_create([
        GuestPass(makerspace=space, holder=holder, kind="day", valid_until=ends_at,
                  valid_from=now - timedelta(days=day), pass_date=now.date() - timedelta(days=day))
        for day in range(501)
    ])
    event = "guest_pass_expiring"
    NotificationEnvelope.objects.bulk_create([
        NotificationEnvelope(
            makerspace=space, recipient=holder, feature="members", stream="membership", audience="requester",
            event=event, source_kind=notifications_guest_passes.SOURCE, source_id=str(row.pk),
            revision=notifications_guest_passes.revision(row.pk, row.valid_until.isoformat()),
            dedup_key=f"expiry-test:{row.pk}",
        )
        for row in passes[:-1]
    ])
    notify = Mock()
    monkeypatch.setattr(notifications_guest_passes, "notify_pass_expiring", notify)

    assert notifications_guest_passes.send_expiring_notices(now=now, makerspace=space) == 1
    assert [call.args[0].pk for call in notify.call_args_list] == [passes[-1].pk]


def test_guest_notice_renders_in_the_recipients_translation_context(monkeypatch, settings):
    settings.PUBLIC_APP_BASE_URL = "https://public.example.test"
    space = SimpleNamespace(name="Lab", slug="lab", timezone="UTC", frontend_domain=None)
    row = SimpleNamespace(makerspace=space, valid_until=timezone.now())
    translations = {
        "Guest pass ending": "Fin du pass",
        "Your guest pass at {space} ends within the hour.": "Votre pass pour {space} expire dans une heure.",
    }

    def catalogue(message):
        return translations.get(message, message) if translation.get_language() == "fr" else message

    def render_for_recipient(**kwargs):
        with translation.override("fr"):
            return kwargs["owner_body"]()

    monkeypatch.setattr(notifications_guest_passes, "gettext", catalogue)
    monkeypatch.setattr(notifications_guest_passes, "fanout", render_for_recipient)

    with translation.override("en"):
        rendered = notifications_guest_passes._send(row, "guest_pass_expiring", object(), "rev")

    assert rendered["subject"] == "Fin du pass"
    assert rendered["text"] == "Votre pass pour Lab expire dans une heure."


@pytest.mark.django_db
def test_profile_open_notice_remains_pending_until_fanout_recovers(settings, monkeypatch):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space = make_space("profile-open-retry")
    install_module(space, "membership")
    membership = member("profile-open-retry", space)
    profile, _ = AccountProfile.objects.update_or_create(
        user=membership.user, defaults={"is_visible": True, "open_notice_pending": True},
    )
    fanout = notifications_profile_open.fanout
    monkeypatch.setattr(notifications_profile_open, "fanout", Mock(side_effect=RuntimeError("temporary failure")))

    assert notifications_profile_open.send_open_notices() == 0
    profile.refresh_from_db()
    assert profile.open_notice_pending is True

    monkeypatch.setattr(notifications_profile_open, "fanout", fanout)
    assert notifications_profile_open.send_open_notices() == 1
    profile.refresh_from_db()
    assert profile.open_notice_pending is False
    assert NotificationEnvelope.objects.filter(
        makerspace=space, recipient=membership.user, source_kind=notifications_profile_open.KIND,
        source_id=str(profile.pk), event=notifications_profile_open.EVENT,
    ).count() == 1
