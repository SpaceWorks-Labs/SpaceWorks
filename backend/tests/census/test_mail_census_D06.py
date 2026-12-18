"""Django mail and SendGrid faults through the real delivery worker and probe."""
import logging
import smtplib
from unittest.mock import MagicMock, Mock

import pytest
from django.core.mail.backends.smtp import EmailBackend as SmtpBackend
from django.db import transaction

from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.integrations import email
from apps.integrations.dispatch import _deliver
from apps.integrations.mail_providers import sendgrid
from apps.integrations.mail_providers.probe_space import probe_space_smtp
from apps.integrations.models import EmailLog
from apps.inventory.models import InventoryProduct
from tests.return_helpers import make_space, make_product, make_accepted_request
from tests.census.cases_census_D06 import site_id, sites_for
from tests.census.exemptions_census_D06 import FAULT_EXEMPTIONS
from tests.census.faults_census_D06 import FAULTS, PRIVATE, Reply, assert_sanitized
from tests.census.adapters.d06_runtime import module_seed
from tests.census.completion_notification_flow_D06 import assert_failure_receipts

pytestmark = [pytest.mark.django_db, pytest.mark.area_email, pytest.mark.area_notifications]


@pytest.fixture(scope="module")
def mail_context(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), module_seed():
        space = make_space("census-d06-mail")
        product = make_product(space)
        make_accepted_request(space, product, 1)
        space.smtp_host, space.smtp_port = "smtp.provider.invalid", 587
        space.smtp_verified_fingerprint = ""
        space.save(update_fields=["smtp_host", "smtp_port", "smtp_verified_fingerprint"])
        yield space
        transaction.set_rollback(True)


def _snapshot():
    return {m._meta.label: list(m.objects.order_by("pk").values()) for m in (
        AuditLog, HardwareRequest, HardwareRequestItem, InventoryProduct)}


def _smtp(fault):
    backend = SmtpBackend(fail_silently=False, timeout=10)
    backend.connection = Mock()
    error = {
        "timeout": TimeoutError(PRIVATE), "connection": ConnectionRefusedError(PRIVATE),
        "http_503": smtplib.SMTPDataError(503, b"unavailable"),
        "malformed": smtplib.SMTPServerDisconnected(PRIVATE),
    }[fault]
    selected = backend.connection.sendmail
    selected.side_effect = error
    return backend, selected, type(error).__name__


def _log():
    return EmailLog.objects.create(to_email="person@example.test", subject="Census",
        text_body="Retained content", stream="account", event="email_test", audience="user",
        connection_kind="platform")


def _worker(backend, selected, error_class, monkeypatch, caplog):
    monkeypatch.setattr(email, "platform_mail_connection", lambda: (backend, "sender@example.test"))
    log = _log()
    before = _snapshot()
    original = EmailLog.objects.filter(pk=log.pk).values().get()
    other = list(EmailLog.objects.exclude(pk=log.pk).order_by("pk").values())
    result = _deliver(log)
    log.refresh_from_db()
    selected.assert_called_once()  # Real Django MIME/send + real worker must reach transport.
    assert result.pk == log.pk
    assert (log.status, log.error, log.attempts, log.sent_at, log.provider_message_id) == (
        "failed", "email_delivery_failed:" + error_class, 1, None, "")
    after = _snapshot()
    assert {k: v for k, v in after.items() if k != AuditLog._meta.label} == {
        k: v for k, v in before.items() if k != AuditLog._meta.label}
    assert_failure_receipts(before[AuditLog._meta.label], space_id=log.makerspace_id,
        integration="email:" + log.connection_kind, source=log)
    assert list(EmailLog.objects.exclude(pk=log.pk).order_by("pk").values()) == other
    mutable = {"status", "error", "attempts", "updated_at", "provider_source", "provider_name",
               "email_retry_at", "email_retryable"}
    current = EmailLog.objects.filter(pk=log.pk).values().get()
    assert {k: v for k, v in current.items() if k not in mutable} == {
        k: v for k, v in original.items() if k not in mutable}
    assert [(r.getMessage(), r.email_log_id, r.error_class) for r in caplog.records
            if r.name == "apps.integrations.dispatch_delivery"] == [
                ("email_delivery_failed", log.pk, error_class)]
    assert_sanitized(caplog.records)


@pytest.mark.parametrize("site", sites_for("smtp_worker"), ids=site_id)
@pytest.mark.parametrize("fault", FAULTS)
def test_smtp_worker_preserves_domain_and_failure_intent(
        site, fault, mail_context, monkeypatch, caplog, settings):
    caplog.set_level(logging.WARNING)
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    _worker(*_smtp(fault), monkeypatch, caplog)


@pytest.mark.parametrize("site", sites_for("smtp_probe"), ids=site_id)
@pytest.mark.parametrize("fault", FAULTS)
def test_smtp_probe_does_not_verify_failed_account(
        site, fault, mail_context, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    backend, selected, error_class = _smtp(fault)
    monkeypatch.setattr(email, "makerspace_mail_connection", lambda *args, **kwargs: (backend, "sender@example.test"))
    space = mail_context
    before = _snapshot()
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    result = probe_space_smtp(actor=None, makerspace=space, recipient="person@example.test")
    selected.assert_called_once()
    assert (result.accepted, result.code, result.verified_at) == (False, "smtp_probe_failed", None)
    space.refresh_from_db()
    assert (space.smtp_verified_fingerprint, space.smtp_verified_at) == ("", None)
    added = list(AuditLog.objects.exclude(pk__in=audit_ids).values("action", "meta", "makerspace_id"))
    assert added == [{"action": "email.smtp_probe_ran", "meta": {
        "accepted": False, "code": "smtp_probe_failed"}, "makerspace_id": space.pk}]
    after = _snapshot()
    assert {k: v for k, v in after.items() if k != AuditLog._meta.label} == {
        k: v for k, v in before.items() if k != AuditLog._meta.label}
    assert [(r.getMessage(), r.makerspace_id, r.error_class) for r in caplog.records
            if r.name == "apps.integrations.mail_providers.probe_space"] == [
                ("space_smtp_probe_failed", space.pk, error_class)]
    assert_sanitized(caplog.records)


@pytest.mark.parametrize("site,fault", [
    pytest.param(site, fault, id=f"{site.key}-{fault}")
    for site in sites_for("sendgrid") for fault in FAULTS
    if (site.key, fault) not in FAULT_EXEMPTIONS])
def test_sendgrid_failure_crosses_real_worker(site, fault, mail_context, monkeypatch, caplog, settings):
    caplog.set_level(logging.WARNING)
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    session = MagicMock()
    session.__enter__.return_value = session
    selected = session.post
    if fault == "http_503":
        selected.return_value = Reply(fault)
        error_class = "ProviderRejected"
    else:
        error_type = sendgrid.requests.Timeout if fault == "timeout" else sendgrid.requests.ConnectionError
        selected.side_effect = error_type(PRIVATE)
        error_class = error_type.__name__
    monkeypatch.setattr(sendgrid.requests, "Session", Mock(return_value=session))
    backend = sendgrid.EmailBackend(api_key="private", timeout=10, fail_silently=False)
    _worker(backend, selected, error_class, monkeypatch, caplog)
    assert selected.call_args.kwargs["timeout"] == (5, 5)
    assert selected.call_args.kwargs["allow_redirects"] is False
