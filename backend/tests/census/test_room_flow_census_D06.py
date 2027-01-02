"""Real delivery worker retains domain rows and retryable outbox on provider failure."""
import logging
from types import SimpleNamespace

import pytest
from django.db import transaction

from apps.audit.models import AuditLog
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.integrations import telegram, webhooks
from apps.integrations.dispatch_channels import _deliver_notification
from apps.integrations.models import NotificationDeliveryLog
from apps.integrations.tasks import _should_retry_notification
from apps.inventory.models import InventoryProduct
from tests.return_helpers import make_accepted_request, make_product
from tests.test_channel_provider_failures import _destination, _log, _space, BOT_TOKEN
from tests.census.cases_census_D06 import sites_for
from tests.census.exemptions_census_D06 import FAULT_EXEMPTIONS
from tests.census.faults_census_D06 import FAULTS, assert_sanitized, pinned_fault, urllib_fault
from tests.census.adapters.d06_runtime import module_seed
from tests.census.completion_notification_flow_D06 import assert_failure_receipts

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_telegram,
              pytest.mark.area_slack, pytest.mark.area_discord, pytest.mark.area_mattermost,
              pytest.mark.area_webhook, pytest.mark.area_lending]


@pytest.fixture(scope="module")
def room_context(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), module_seed():
        contexts = {}
        for channel in ("telegram", "slack", "discord", "mattermost", "webhook"):
            space = _space(f"census-d06-{channel}", channel)
            destination = _destination(space, channel)
            product = make_product(space)
            loan = make_accepted_request(space, product, 1)
            contexts[channel] = (space, destination, loan)
        yield contexts
        transaction.set_rollback(True)


def _snapshot():
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in (
        AuditLog, EvidencePhoto, HardwareRequest, HardwareRequestItem, InventoryProduct)}


class RoomContractFailure(AssertionError):
    """Provider reached, but the worker accepted an unproven delivery."""


def _parameters():
    for channel in ("telegram", "slack", "discord", "mattermost", "webhook"):
        for fault in FAULTS:
            family = "legacy_telegram" if channel == "telegram" else "room_webhook"
            if any((site.key, fault) in FAULT_EXEMPTIONS for site in sites_for(family)):
                continue
            marks = ()
            yield pytest.param(channel, fault, id=f"{channel}-{fault}", marks=marks)


@pytest.mark.parametrize("channel,fault", list(_parameters()))
def test_room_worker_retains_domain_and_retry_intent(
        room_context, channel, fault, monkeypatch, settings, caplog):
    caplog.set_level(logging.WARNING)
    settings.TELEGRAM_BOT_TOKEN = BOT_TOKEN
    space, destination, _loan = room_context[channel]
    log = _log(space, destination)
    baseline = _snapshot()
    other_logs = list(NotificationDeliveryLog.objects.exclude(pk=log.pk).order_by("pk").values())
    original = NotificationDeliveryLog.objects.filter(pk=log.pk).values().get()
    if channel == "telegram":
        send, _reply = urllib_fault(monkeypatch, telegram.urllib_request, fault)
        error_class = "TelegramDeliveryError"
    else:
        target = SimpleNamespace(url="https://provider.invalid/hook", addresses=(object(),),
                                 request_target="/hook", host_header="provider.invalid")
        monkeypatch.setattr(webhooks, "resolve_webhook_target", lambda *_: target)
        connection, _reply = pinned_fault(monkeypatch, webhooks, fault)
        send, error_class = connection.request, "WebhookDeliveryError"
    returned = _deliver_notification(log)
    log.refresh_from_db()
    send.assert_called_once()
    assert returned.pk == log.pk
    expected = ("failed", f"notification_delivery_failed:{error_class}", 1, None)
    actual = (log.status, log.error, log.attempts, log.sent_at)
    if actual != expected:
        raise RoomContractFailure(f"Expected {expected!r}, got {actual!r}")
    assert _should_retry_notification(log) is True
    send.assert_called_once()
    after = _snapshot()
    assert {k: v for k, v in after.items() if k != AuditLog._meta.label} == {
        k: v for k, v in baseline.items() if k != AuditLog._meta.label}
    assert_failure_receipts(baseline[AuditLog._meta.label], space_id=space.pk,
        integration=f"room:{channel}:{destination.pk}", source=log)
    assert list(NotificationDeliveryLog.objects.exclude(pk=log.pk).order_by("pk").values()) == other_logs
    current = NotificationDeliveryLog.objects.filter(pk=log.pk).values().get()
    mutable = {"status", "error", "attempts", "sent_at", "updated_at"}
    assert {key: value for key, value in current.items() if key not in mutable} == {
        key: value for key, value in original.items() if key not in mutable}
    assert [(r.getMessage(), r.notification_log_id, r.channel) for r in caplog.records
            if r.getMessage() == "notification_delivery_failed"] == [
                ("notification_delivery_failed", log.pk, channel)]
    assert_sanitized(caplog.records)
