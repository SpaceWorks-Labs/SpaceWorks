import ast
import json
import logging
import time
from datetime import date
from pathlib import Path

import pytest
import stripe
from django.core.cache import cache
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices.throttles import AdapterDeviceThrottle
from apps.managed_hosting import billing, limit_defaults, limit_thresholds, mismatch_notice, platform_limits, space_quotas
from apps.managed_hosting import throttle_rates, usage
from apps.managed_hosting.models import HostingInvoice, HostingInvoiceReceipt, PlatformHostingBillingSettings
from apps.managed_hosting.models import PlatformLimitDefault, PlatformThrottleRate
from apps.outbound_throttles import AnthiasPlayerThrottle
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from config.throttles import DeploymentUserRateThrottle
from tests.r2_superadmin_local.helpers import api, space, superadmin


@pytest.mark.django_db
def test_threshold_sweep_skips_archived_suspended_and_gated_spaces(monkeypatch, caplog):
    overrides = {"members": 1}
    archived = space("threshold-archived", archived_at=timezone.now(), resource_limit_overrides=overrides)
    suspended = space("threshold-suspended", lifecycle_state="suspended", resource_limit_overrides=overrides)
    gated = space("threshold-gated", resource_limit_overrides=overrides)
    live = space("threshold-live", resource_limit_overrides=overrides)
    checked = set()

    def sweep(candidate):
        checked.add(candidate.pk)
        if candidate.pk == gated.pk:
            raise SourceMigrationGateClosed("Frozen")
        return {"notified": [], "reset": []}

    monkeypatch.setattr(limit_thresholds, "sweep_space", sweep)
    with caplog.at_level(logging.DEBUG, logger=limit_thresholds.__name__):
        totals = limit_thresholds.sweep_all()
    assert checked == {gated.pk, live.pk}
    assert archived.pk not in checked and suspended.pk not in checked
    assert totals == {"spaces": 1, "notified": 0, "reset": 0}
    assert [record.message for record in caplog.records if record.name == limit_thresholds.__name__] == [
        "limit_threshold_sweep_skipped",
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("switch", ["MANAGED_PLANS_ENABLED", "MANAGED_BILLING_ONLINE_ENABLED"])
def test_signed_capture_settles_while_checkout_is_disabled(settings, switch):
    settings.MANAGED_PLANS_ENABLED = True
    settings.MANAGED_BILLING_ONLINE_ENABLED = True
    lab = space("callback-switch")
    invoice = billing.create_invoice(superadmin(), {
        "makerspace_id": lab.pk, "amount_minor": 500, "currency": "usd",
        "description": "Hosting", "due_on": date.today(),
    })
    secret = "whsec_test_hosting_switch"
    config = PlatformHostingBillingSettings.load()
    config.provider = "stripe"
    config.set_secret("stripe_webhook_secret", secret)
    config.save()
    setattr(settings, switch, False)

    body = json.dumps({
        "id": "evt_checkout_switch", "object": "event", "type": "checkout.session.completed",
        "data": {"object": {
            "id": "cs_checkout_switch", "object": "checkout.session", "payment_status": "paid",
            "metadata": {"hosting_invoice_id": str(invoice.pk)}, "amount_total": 500,
            "currency": "usd", "payment_intent": "pi_checkout_switch",
        }},
    })
    stamp = int(time.time())
    digest = stripe.WebhookSignature._compute_signature(f"{stamp}.{body}", secret)
    client = api()
    url = reverse("managed-hosting-stripe-webhook")
    unsigned = client.post(url, body, content_type="application/json")
    assert (unsigned.status_code, unsigned.data) == (400, {"detail": "Invalid signature."})
    invoice.refresh_from_db()
    assert (invoice.status, invoice.receipts.count()) == (HostingInvoice.Status.OPEN, 0)

    for _ in range(2):
        response = client.post(url, body, content_type="application/json",
                               HTTP_STRIPE_SIGNATURE=f"t={stamp},v1={digest}")
        assert (response.status_code, response.data) == (200, {"received": True})
    invoice.refresh_from_db()
    assert invoice.status == HostingInvoice.Status.PAID
    assert list(invoice.receipts.values_list("method", "reference", "amount_minor")) == [
        (HostingInvoiceReceipt.Method.ONLINE_STRIPE, "pi_checkout_switch", 500),
    ]
    assert AuditLog.objects.filter(action="managed_hosting.invoice_paid", target_id=str(invoice.pk)).count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("throttle", [DeploymentUserRateThrottle, AdapterDeviceThrottle, AnthiasPlayerThrottle])
def test_fixed_window_throttles_load_overrides_on_cache_miss(throttle):
    PlatformThrottleRate.objects.create(scope=throttle.scope, rate="1/min")
    cache.delete(throttle_rates.CACHE_KEY)

    assert throttle().get_rate() == "1/min"
    with CaptureQueriesContext(connection) as queries:
        assert throttle().get_rate() == "1/min"
    assert not [query for query in queries.captured_queries if "platformthrottlerate" in query["sql"].lower()]


@pytest.mark.django_db
@pytest.mark.parametrize(("model", "fields", "cache_key"), [
    (PlatformThrottleRate, {"scope": "login", "rate": "20/min"}, throttle_rates.CACHE_KEY),
    (PlatformLimitDefault, {"key": "members", "value": 20}, limit_defaults.CACHE_KEY),
])
def test_limit_cache_invalidates_after_save_and_delete_commit(model, fields, cache_key,
                                                               django_capture_on_commit_callbacks):
    previous = {"previous": 30}
    cache.set(cache_key, previous)
    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            row = model.objects.create(**fields)
            assert cache.get(cache_key) == previous
    assert cache.get(cache_key) is None

    cache.set(cache_key, previous)
    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            row.delete()
            assert cache.get(cache_key) == previous
    assert cache.get(cache_key) is None


@pytest.mark.django_db
def test_throttle_cache_delete_failure_does_not_break_save(monkeypatch, django_capture_on_commit_callbacks):
    def broken_delete(*args, **kwargs):
        raise ConnectionError("cache unavailable")

    monkeypatch.setattr(cache, "delete", broken_delete)
    with django_capture_on_commit_callbacks(execute=True):
        row = PlatformThrottleRate.objects.create(scope="login", rate="20/min")
    assert PlatformThrottleRate.objects.get(pk=row.pk).rate == "20/min"


@pytest.mark.django_db
def test_zero_platform_allowance_reports_limit_level():
    lab = space("platform-zero", resource_limit_overrides={"platform_sms_monthly": 0})
    row = next(row for row in usage.plan_usage(lab)["platform_resources"] if row["key"] == "platform_sms_monthly")
    assert (row["limit"], row["percent"], row["level"]) == (0, 100.0, "limit")


def test_platform_limit_copy_is_in_the_english_catalogue():
    catalogue = Path(usage.__file__).resolve().parents[2] / "locale/en/LC_MESSAGES/django.po"
    msgids = set()
    for block in catalogue.read_text(encoding="utf-8").split("\n\n"):
        fragments = []
        for line in block.splitlines():
            if line.startswith("msgid "):
                fragments = [ast.literal_eval(line.removeprefix("msgid "))]
            elif fragments and line.startswith('"'):
                fragments.append(ast.literal_eval(line))
            elif fragments:
                break
        if fragments:
            msgids.add("".join(fragments))
    assert set(platform_limits.LABELS.values()) | set(space_quotas.LABELS.values()) <= msgids
    assert "This space has used the {what} allowed by the platform ({limit})." in msgids
    assert "{label}: {percent} of the plan is used." in msgids
    # line-platform-02-r2 P2-F5: the monthly plan allowances and their refusal.
    from apps.managed_hosting import enforcement
    assert set(enforcement.MONTHLY_LABELS.values()) <= msgids
    assert "This space has used the {what} included in its plan ({limit})." in msgids


@pytest.mark.django_db
@pytest.mark.parametrize(("default", "override"), [
    ("60/minute", "60/min"),
    ("10/hr", "10/hour"),
    ("1000000/day", "900000/day"),
])
def test_platform_rate_table_accepts_drf_default_periods(settings, default, override):
    scope = "limit_regression"
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {
        **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], scope: default,
    }}
    url = "/api/v1/admin/platform/request-limits"
    client = api(superadmin())
    response = client.get(url)
    assert response.status_code == 200
    row = next(row for row in response.data if row["scope"] == scope)
    assert (row["default"], row["rate"], row["overridden"]) == (default, default, False)

    saved = client.put(f"{url}/{scope}", {"rate": override}, format="json")
    assert (saved.status_code, saved.data["rate"], saved.data["overridden"]) == (200, override, True)


def test_purged_invoice_mismatch_has_an_operator_error(caplog):
    invoice = HostingInvoice(pk=15, makerspace_id=None, makerspace_id_snapshot=44)
    mismatch_notice.notify_superadmins(invoice, "pi_missing_space")
    record, = [record for record in caplog.records if record.name == mismatch_notice.__name__]
    assert (record.levelno, record.message) == (logging.ERROR, "hosting_mismatch_notice_missing_space")
    assert (record.hosting_invoice_id, record.makerspace_id_snapshot) == (15, 44)
