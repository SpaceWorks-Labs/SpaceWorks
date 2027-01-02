
"""Regression tests for rendering, retry fairness and integration health."""
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.events.programme.broadcast_content import pack, render_content
from apps.integrations import email, fanout_jobs, health_status
from apps.integrations.admin_destinations import NotificationDestinationAdminForm
from apps.integrations.broadcasts_templates import render, validate_strings
from apps.integrations.email_templates import _render_strings
from apps.integrations.email_templates_registry import HARDWARE_FIELDS
from apps.integrations.email_templates_registry_defaults import HARDWARE_REQUESTER_DEFAULTS
from apps.integrations.health_chat import _destinations_section
from apps.integrations.models import EmailLog, NotificationDeliveryLog, NotificationDestination
from apps.audit.models import AuditLog
from apps.maintenance.repairs import optin
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import tenant_write
from tests.integrations.reconciliation_helpers import account
from tests.l3_local.helpers import card_space
from tests.maintenance.l16_helpers import external, world
from tests.messaging.canonical_helpers import envelope
from tests.return_helpers import make_space


def test_email_and_booking_broadcast_render_plain_text_and_escape_html():
    name = "D'Souza & Co <b>"
    rendered = _render_strings("Hi {{ name }}", "Hi {{ name }}", "<p>{{ name }}</p>", {"name": name})
    assert rendered == {
        "subject": f"Hi {name}",
        "text_body": f"Hi {name}",
        "html_body": "<p>D&#x27;Souza &amp; Co &lt;b&gt;</p>",
    }
    assert render("Hi {{ name }}", "Hello {{ name }}", {"name": "O'Brien & Co\nTeam"}) == {
        "subject": "Hi O'Brien & Co Team",
        "text_body": "Hello O'Brien & Co\nTeam",
        "html_body": "",
    }


def test_programme_broadcast_keeps_literal_entities_in_plain_text():
    subject = "An update &amp; an invitation"
    body = "Hello {{ name }} &amp; friends"
    campaign = SimpleNamespace(render_schema_version=2, subject=subject,
                               body=pack(subject, body, ctas=[], design="classic"), design="classic")
    result = render_content(campaign, {"name": "O'Brien"})
    assert result["subject"] == subject
    assert result["text_body"] == "Hello O'Brien &amp; friends"
    assert "Hello O&#x27;Brien &amp;amp; friends" in result["html_body"]


def test_default_request_receipt_and_username_label_refer_to_accounts():
    receipt = HARDWARE_REQUESTER_DEFAULTS["request_received"]["text"]
    assert "If you have a member account, sign in to check the status of your request." in receipt
    field = next(item for item in HARDWARE_FIELDS if item["name"] == "request.requester_username")
    assert str(field["description"]) == "Requester account username."


@pytest.mark.parametrize("subject,body,field", [
    ("Hi {{ nickname }}", "Body", "subject"),
    ("Subject", "Hi {{ nickname }}", "body"),
])
def test_invalid_broadcast_placeholder_is_reported_on_its_field(subject, body, field):
    with pytest.raises(ValidationError) as error:
        validate_strings(subject, body, ["name"])
    assert error.value.status_code == 400
    assert error.value.get_codes() == {field: "invalid"}


def test_destination_form_does_not_render_signing_material():
    fields = NotificationDestinationAdminForm().fields
    assert {"signing_secret", "previous_signing_secret", "previous_secret_valid_until"}.isdisjoint(fields)


@pytest.mark.django_db
def test_makerspace_email_counts_a_pending_outbox_row(settings, django_capture_on_commit_callbacks):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    space = card_space("messages-pending-email")
    with django_capture_on_commit_callbacks(execute=False):
        assert email.send_makerspace_email(space, "Subject", "Body", ["tech@example.test"]) == 1
    assert EmailLog.objects.get(makerspace=space, to_email="tech@example.test").status == "pending"


@pytest.mark.django_db
def test_technician_opt_in_reports_queued_email_as_accepted(settings):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    setup = world("messages-tech-opt-in")
    setup.space.enabled_modules = sorted(set(setup.space.enabled_modules) | {"email"})
    setup.space.save(update_fields=["enabled_modules"])
    contact = external(setup)
    result = optin.create_link(setup.manager, contact)
    assert result["emailed"] is True
    audit = AuditLog.objects.get(makerspace=setup.space, action="technician.opt_in_link_created")
    assert audit.meta["emailed"] is True


@pytest.mark.django_db
def test_flush_reaches_eligible_mail_beyond_contentless_rows_and_a_frozen_tenant(settings, monkeypatch):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    EmailLog.objects.bulk_create([
        EmailLog(to_email="proof@example.test", subject="Proof", status="failed") for _ in range(101)
    ])
    frozen = EmailLog.objects.create(makerspace=make_space("messages-frozen-mail"), to_email="one@example.test",
                                     subject="Subject", text_body="Stored", status="failed")
    eligible = EmailLog.objects.create(makerspace=make_space("messages-ready-mail"), to_email="two@example.test",
                                       subject="Subject", text_body="Stored", status="failed")
    visits = []

    def retry(actor, log):
        visits.append(log.pk)
        if log.pk == frozen.pk:
            raise SourceMigrationGateClosed("Frozen")

    monkeypatch.setattr("apps.integrations.management.commands.flush_email_outbox.retry_email_log", retry)
    stdout = StringIO()
    call_command("flush_email_outbox", limit=1, stdout=stdout)
    assert visits == [frozen.pk, eligible.pk]
    assert stdout.getvalue().strip() == "retried 1, skipped 1"


@pytest.mark.django_db(transaction=True)  # the worker runs outside the producer's transaction
def test_unimportable_fanout_job_finishes_as_dead():
    space = make_space("messages-fanout")
    intent = envelope(space, account(), key="missing-fanout-module")
    intent.context = {"fanout": {"fn": "apps.no_such_module.dispatch", "args": [], "kwargs": {},
                                 "state": "queued", "attempts": 0}}
    with tenant_write(space.pk):
        intent.save(update_fields=["context"])
    assert fanout_jobs.run(intent) is False
    intent.refresh_from_db()
    assert intent.processed_at is not None
    assert (intent.context["fanout"]["state"], intent.context["fanout"]["error"]) == ("dead", "unknown_job")


@pytest.mark.django_db
def test_email_failure_history_stays_visible_after_health_recovers():
    space = make_space("messages-email-health")
    failed = EmailLog.objects.create(makerspace=space, to_email="mail@example.test", subject="Old", status="failed")
    with tenant_write(space.pk):
        EmailLog.objects.filter(pk=failed.pk).update(created_at=timezone.now() - timedelta(days=40))
    EmailLog.objects.create(makerspace=space, to_email="mail@example.test", subject="New", status="sent",
                            sent_at=timezone.now())

    result = health_status._email_section(space)
    assert result["status"] == "ok"
    assert result["failed"] == 1
    assert result["last_failure"]["subject"] == "Old"
    assert health_status._section_needs_attention(result) is False


@pytest.mark.django_db
def test_inactive_chat_with_large_failure_history_has_one_latest_error(monkeypatch):
    space = make_space("messages-chat-health")
    room = NotificationDestination.objects.create(makerspace=space, channel="telegram",
                                                  label="Retired room", is_active=False,
                                                  telegram_chat_id="-1001")
    with tenant_write(space.pk):
        NotificationDeliveryLog.objects.bulk_create([
            NotificationDeliveryLog(makerspace=space, destination=room, channel="telegram", feature="hardware_requests",
                                    event="accepted", status="failed", error=f"Error {i}") for i in range(500)
        ])
    monkeypatch.setattr("apps.integrations.health_chat._channel_configured", Mock(return_value=True))
    with CaptureQueriesContext(connection) as queries:
        result = _destinations_section(space)
    assert result["status"] == "ok"
    assert result["destinations"][0]["failed"] == 500
    assert result["destinations"][0]["last_failure"]["error"] == "Error 499"
    assert len(queries) == 5
    assert any('DISTINCT ON ("integrations_notificationdeliverylog"."destination_id")' in q["sql"] for q in queries)
