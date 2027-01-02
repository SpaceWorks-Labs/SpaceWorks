"""Support is a transport contract, never a grant or a substitute for source proof."""
from types import SimpleNamespace

import pytest

from apps.integrations.notification_catalog_programme_updates import PROGRAMME_UPDATES
from apps.integrations.notification_policy_support import descriptors

pytestmark = pytest.mark.area_notifications


def test_reviewed_legacy_sources_are_registered_in_their_actual_transport():
    from apps.integrations.notification_catalog_legacy import ROWS
    from apps.integrations.notification_sources import SOURCES as envelopes
    from apps.integrations.delivery_sources import SOURCES as mail
    for category, event, kind, audience, _, _, transport, _ in ROWS:
        if transport == "envelope":
            assert kind in envelopes, (category, event, kind, audience)
            assert callable(envelopes[kind].eligible)
        elif transport == "mail":
            assert kind in mail, (category, event, kind, audience)
            assert callable(mail[kind].prepare)
        else:
            assert transport in {"direct", "room", "webhook"}


@pytest.mark.parametrize("event", PROGRAMME_UPDATES)
@pytest.mark.django_db
def test_central_programme_renderer_uses_the_current_private_editor(event):
    from apps.accounts.models import User
    from apps.integrations.models_email import EmailTemplate
    from apps.integrations.notification_sources import render
    from apps.integrations.notification_catalog_programme_updates import DESCRIPTORS
    from tests.return_helpers import make_space
    space = make_space("fix3-programme-copy")
    user = User.objects.create_user("fix3-programme-owner")
    source = next(row for row in DESCRIPTORS if row["event"] == event)
    EmailTemplate.objects.create(makerspace=space, stream="events", audience="requester", key=event,
        subject="Private update for {{ makerspace.name }}", text_body="Sign in to review the current record.",
        html_body="<p>Sign in to review the current record.</p>", is_active=True)
    envelope = SimpleNamespace(source_kind=source["source_kind"], event=event, makerspace=space, recipient=user)
    assert render(envelope) == {"subject": "Private update for fix3-programme-copy",
        "text": "Sign in to review the current record.", "html": "<p>Sign in to review the current record.</p>",
        "link": "/m/fix3-programme-copy/member"}


def test_review_queues_keep_private_choices_and_webhooks_and_presence_keep_their_transports():
    for category, event in (("events", "reimbursement.queue"), ("payments", "event_payout.payee_review_required")):
        row, = descriptors(category, event)
        assert (row["audience"], row["rooms"], row["transport"]) == ("staff", False, "envelope")
        assert set(row["media"]) == {"email", "in_app", "native_push", "telegram", "slack", "mattermost", "discord", "sms", "whatsapp"}
    for category, event in (("events", "event_loan_linked"), ("bookings", "booking_loan_unlinked"),
                            ("payments", "shop_order_delivered")):
        assert [(row["media"], row["transport"], row["rooms"]) for row in descriptors(category, event)] == [
            (("webhook",), "webhook", False)]
    assert [row["media"] for row in descriptors("presence", "expired")] == [("in_app", "native_push")]


def test_legacy_text_support_requires_the_reviewed_event_and_audience_projection():
    from apps.integrations.notification_catalog_legacy import ROWS
    from apps.integrations.messaging.projections import PROJECTION_KEYS, SMS_DEFAULT_TEXTS
    for category, event in {(row[0], row[1]) for row in ROWS}:
        for row in descriptors(category, event):
            if row.get("transport") != "envelope":
                continue
            if set(row["media"]) & {"sms", "whatsapp"}:
                audience = "member" if row["audience"] == "requester" else row["audience"]
                key = (category, event, audience)
                assert key in PROJECTION_KEYS, row
                if key == ("events", "mentor_help_update", "member"):
                    from apps.integrations.notification_projection import whatsapp_text
                    envelope = SimpleNamespace(feature=category, event=event, audience=audience,
                        source_kind=row["source_kind"], context={"makerspace.name": "Workshop"})
                    assert whatsapp_text(envelope) == "Open Mentor Desk to review the current help queue."
                    assert key not in SMS_DEFAULT_TEXTS
                    assert "whatsapp" in row["media"] and "sms" not in row["media"]
                else:
                    assert SMS_DEFAULT_TEXTS[key].strip(), row


def test_security_mail_support_keeps_fixed_wording_and_immediate_timing():
    for event in ("security_login_new_device", "security_password_changed", "security_mfa_changed", "security_account_locked"):
        rows = descriptors("api_access", event)
        row = rows[0]
        assert (row["source_kind"], row["transport"], row["media"], row["quiet_hours"]) == (
            "accounts.security_alert", "mail", ("email",), False)
        assert [(item["source_kind"], item["media"], item["quiet_hours"]) for item in rows[1:]] == (
            [] if event == "security_account_locked" else [
                ("accounts.security_medium", ("sms", "whatsapp", "native_push", "telegram", "slack", "mattermost", "discord"), False)])
