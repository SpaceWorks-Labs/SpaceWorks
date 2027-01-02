"""Reconstructable invitations survive real free-profile allowance/tick deferrals."""
import gettext as python_gettext
import re
import time
from datetime import timedelta

import pytest
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.utils import timezone, translation

from apps.events.orders_attendees import prepare_invite, claim_url
from apps.events.models import Event
from apps.events.orders_claims import find_claim
from apps.integrations.delivery_content import content
from apps.integrations.mail_providers.budget import models, reserve, settle, reset_at
from apps.integrations.mail_providers.budget_config import account_budget
from apps.integrations.mail_providers.delivery import deadline
from apps.integrations.mail_providers.outbox import drain
from apps.integrations.mail_providers.selection import stored_config
from apps.integrations.models import EmailLog, PlatformEmailSettings
from apps.integrations.services import retry_email_log
from apps.space_controls.write_policy import _permits
from tests.events.invitation_recovery_support_r26 import held_invitation, frozen, original_intent

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events,
              pytest.mark.usefixtures("events_rail")]  # the pending order must hold its seat (decision 2144)


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("reason", ["daily", "monthly", "tick"])
def test_free_drain_preserves_original_invitation_through_known_deferral(kind, reason, settings, monkeypatch):
    monkeypatch.setattr(EmailMultiAlternatives, "send", lambda *a, **k: 1)
    world = held_invitation(kind)
    # A monthly deferral can be 31 days long, and a claim mail for an event that is over is rightly dropped.
    later = timezone.now() + timedelta(days=60)
    Event.objects.filter(pk=world.seat.event_id).update(starts_at=later, ends_at=later + timedelta(hours=2))
    before = frozen(world)
    cfg = PlatformEmailSettings.load()
    cfg.email_provider = "resend"
    cfg.from_email = "mail@example.org"
    cfg.set_email_provider_config({"api_key": "r26-private-provider-key"})
    cfg.save()
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    settings.FREE_EMAIL_ACCOUNT_KEY = "r26-account"
    settings.FREE_EMAIL_PROVIDER = "resend"
    settings.FREE_EMAIL_DAILY_CAP = 1
    settings.FREE_EMAIL_MONTHLY_CAP = 1 if reason == "monthly" else 10
    settings.FREE_EMAIL_RESET_TIMEZONE = "UTC"
    settings.FREE_EMAIL_ACCOUNTS = {}
    account = account_budget(stored_config(cfg))
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    if reason != "tick":
        prior = EmailLog.objects.create(to_email="earlier@example.org", subject="Earlier", status="sent")
        receipt = reserve(account, log=prior, attempt_key="earlier-accepted", recipients=1)
        settle(receipt, "accepted", log=prior)
    sent = []
    def transport(message, **kwargs):
        assert not connection.in_atomic_block and _permits.get() == frozenset()
        sent.append((message.to, message.body))
        return 1
    monkeypatch.setattr(EmailMultiAlternatives, "send", transport)
    retry_email_log(None, world.log)
    world.log.refresh_from_db()
    assert (world.log.status, world.log.source_metadata["quota_admission"]) == ("pending", "reserved")
    guards = []
    def consume_tick():
        guards.append(True)
        if len(guards) == 2:
            deadline.set(time.monotonic())  # Tick expires after claim, before transport.
    result = drain(monotonic_deadline=time.monotonic() + 25, guard=consume_tick if reason == "tick" else None)
    assert result["processed"] == 1
    world.log.refresh_from_db()
    code = {"daily": "email_daily_budget_reached", "monthly": "email_monthly_budget_reached",
            "tick": "email_tick_budget_exhausted"}[reason]
    retry_at = now + timedelta(minutes=10) if reason == "tick" else reset_at(now, "UTC", monthly=reason == "monthly")
    assert (world.log.status, world.log.email_retryable, world.log.error, world.log.email_retry_at,
            world.log.attempts) == ("pending", True, code, retry_at, 0)
    assert sent == []
    original_intent(world, before)
    now = retry_at + timedelta(seconds=1)
    assert drain(monotonic_deadline=time.monotonic() + 25)["processed"] == 1
    world.log.refresh_from_db()
    assert (world.log.status, world.log.error, world.log.email_retry_at, world.log.attempts) == ("sent", "", None, 1)
    assert len(sent) == 1 and sent[0][0] == [world.seat.attendee_email]
    token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", sent[0][1]).group(1)
    assert find_claim(token).pk == world.seat.pk
    assert drain(monotonic_deadline=time.monotonic() + 25)["processed"] == 0
    assert len(sent) == 1
    assert models()[1].objects.filter(log_id=world.log.pk, state="accepted").count() == 1
    original_intent(world, before)


def test_recoverable_source_renders_translated_instructions_and_exact_url(monkeypatch):
    monkeypatch.setattr(EmailMultiAlternatives, "send", lambda *a, **k: 1)
    world = held_invitation("tickets")
    world.buyer.display_name = world.buyer.first_name = world.buyer.last_name = ""
    world.buyer.save(update_fields=["display_name", "first_name", "last_name"])
    from django.utils.translation import trans_real
    translated = python_gettext.GNUTranslations()
    translated.plural = lambda count: int(count != 1)
    translated.to_language = lambda: "fr"
    translated._catalog = {
        "Someone": "Une personne",
        "{buyer} has a ticket for you to {title} at {space}.\nSign in or create your account with this email address, then claim your place here:\n{claim_url}\n":
            "{buyer} vous invite ? {title} ? {space}.\nConnectez-vous avec cette adresse puis r?clamez votre place :\n{claim_url}\n",
        "This is a reminder: the place is still waiting for you.\n": "Rappel : votre place vous attend.\n",
    }
    monkeypatch.setitem(trans_real._translations, "fr", translated)
    world.log.source_metadata["reminder"] = True
    with translation.override("fr"):
        assert prepare_invite(world.log) is True
    text = content(world.log).text_body
    assert "Une personne vous invite" in text and "Connectez-vous avec cette adresse" in text
    assert "Rappel : votre place vous attend." in text
    token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", text).group(1)
    assert claim_url(token, world.space) in text and find_claim(token).pk == world.seat.pk
    world.log.refresh_from_db()
    assert (world.log.text_body, world.log.html_body) == ("", "")
