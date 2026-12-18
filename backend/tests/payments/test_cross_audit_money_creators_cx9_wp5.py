"""547.3: usage JSON, serializer and OpenAPI preserve separate exact currencies."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import path, reverse
from drf_spectacular.generators import SchemaGenerator

from apps.audit.models import AuditLog
from apps.admin_api.serializers_platform_monitoring import MakerspaceUsageSerializer
from apps.makerspaces.usage_snapshot import usage_snapshot
from apps.managed_hosting.limit_catalogue import amount_usage
from apps.managed_hosting.serializers import HostingPlanUsageSerializer
from apps.managed_hosting.usage import plan_usage
from apps.managed_hosting.views_limit_defaults import SpaceLimitsUsageView
from apps.managed_hosting.views_limits import SpaceLimitsSerializer
from apps.managed_hosting.limits_console import limit_rows
from apps.payments.donations.models import DonationCampaign
from apps.payments.models import ManualSettlement, Payment
from tests.payments.ledger_fixtures_cx11b_g5 import seed
from tests.payments.route_support_cx11b_g5 import no_domain_writes
from tests.payments.money_subject_cx11b_p2 import subject
from tests.r2_superadmin_local.helpers import api, superadmin
from tests.return_helpers import make_space, settlement_payload

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger, pytest.mark.area_payments]
KEYS = ["payments_monthly_amount", "platform_payments_monthly_amount"]
EXPECTED = [
    {"currency": "KWD", "used": "1.234", "remaining": "98.766", "percent": 1.2},
    {"currency": "USD", "used": "9.99", "remaining": "90.01", "percent": 10.0},
]
# amount_usage is a service contract; DRF converts its Decimal percentages for JSON.
SERVICE_EXPECTED = [{**row, "percent": Decimal(str(row["percent"]))} for row in EXPECTED]


def money_rows(s, usd_path="connect"):
    s.space.resource_limit_overrides = dict.fromkeys(KEYS, 100)
    s.space.save(update_fields=["resource_limit_overrides"])
    # The seed's unrelated INR debt is excluded from the presentation fixture.
    Payment.objects.filter(pk=s.payment.pk).update(status="canceled")
    for currency, amount in [("usd", "9.99"), ("kwd", "1.234")]:
        kind, row, person = subject(s.space, "membership")
        Payment.objects.create(makerspace=s.space, subject_type=kind, subject_id=row.pk,
            member=person, amount=amount, currency=currency, created_by=s.actor,
            provider="stripe", stripe_provider=usd_path if currency == "usd" else "connect")


def check_amount_rows(rows):
    selected = {row["key"]: row for row in rows if row["key"] in KEYS}
    assert set(selected) == set(KEYS)
    for row in selected.values():
        assert (row["unit"], row["used"], row["percent"]) == ("amount", None, 10.0)
        assert row["amounts"] == EXPECTED


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_amount_limit_http_json_and_all_usage_serializers_agree(native):
    s = seed(native)
    money_rows(s)
    before = list(Payment.objects.order_by("pk").values()), AuditLog.objects.count()
    with no_domain_writes():
        response = s.client.get(f"/api/v1/admin/makerspace/{s.space.pk}/limits")
    assert response.status_code == 200
    check_amount_rows(response.json()["rows"])
    console = SpaceLimitsSerializer(limit_rows(s.space)).data
    check_amount_rows(console["quota_rows"] + console["platform_rows"])
    plan = HostingPlanUsageSerializer(plan_usage(s.space)).data
    check_amount_rows(plan["space_quota_resources"] + plan["platform_resources"])
    resources = MakerspaceUsageSerializer(usage_snapshot(s.space)).data["resources"]
    selected = {row["key"]: row for row in resources if row["key"] in KEYS}
    assert set(selected) == set(KEYS)
    for row in selected.values():
        # UsageResourceSerializer deliberately has no top-level percent field.
        assert "percent" not in row
        assert (row["unit"], row["used"], row["limit"], row["amounts"]) == ("amount", None, 100, EXPECTED)
    # The role allowance serializes instead of returning raw service dictionaries.
    allowance = s.client.get(f"/api/v1/admin/makerspace/{s.space.pk}/allowances")
    assert allowance.status_code == 200
    assert next(r for r in allowance.json()["rows"] if r["key"] == KEYS[0])["amounts"] == EXPECTED
    assert (list(Payment.objects.order_by("pk").values()), AuditLog.objects.count()) == before


def test_platform_console_http_keeps_labelled_exact_amounts():
    s = seed(False)
    money_rows(s)
    response = api(superadmin("wp5-amount-root")).get(f"/api/v1/admin/platform/spaces/{s.space.pk}/limits")
    assert response.status_code == 200
    check_amount_rows(response.json()["quota_rows"] + response.json()["platform_rows"])


def test_amount_schema_is_a_labelled_decimal_string_and_matches_json():
    s = seed(False)
    money_rows(s)
    schema = SchemaGenerator(patterns=[path("usage/<int:makerspace_id>", SpaceLimitsUsageView.as_view())]
                             ).get_schema(request=None, public=True)
    components = schema["components"]["schemas"]
    properties = components["CurrencyLimitUsage"]["properties"]
    assert properties["used"]["type"] == "string"
    assert properties["used"]["pattern"] == r"^\d+(?:\.\d+)?$"
    assert properties["currency"]["pattern"] == r"^[A-Z]{3}$"
    assert components["LimitUsageRow"]["properties"]["amounts"]["items"] == {
        "$ref": "#/components/schemas/CurrencyLimitUsage"}
    response = s.client.get(f"/api/v1/admin/makerspace/{s.space.pk}/limits")
    assert response.status_code == 200
    check_amount_rows(response.json()["rows"])


@pytest.mark.parametrize("key", KEYS)
def test_currency_usage_scopes_month_tenant_vendor_and_canceled_rows(key, monkeypatch):
    from apps.managed_hosting.space_quotas import month_start
    s = seed(False)
    money_rows(s)
    other = make_space("wp5-foreign-usage")
    kind, row, person = subject(other, "membership")
    Payment.objects.create(makerspace=other, subject_type=kind, subject_id=row.pk, member=person,
        amount="999.99", currency="usd", created_by=person, provider="stripe", stripe_provider="connect")
    usd = Payment.objects.get(makerspace=s.space, currency="usd")
    start = month_start()
    monkeypatch.setattr("apps.managed_hosting.space_quotas.month_start", lambda: start)
    Payment.objects.filter(pk=usd.pk).update(created_at=start - timedelta(microseconds=1))
    assert amount_usage(s.space, key, 100)["amounts"] == SERVICE_EXPECTED[:1]
    Payment.objects.filter(pk=usd.pk).update(created_at=start)
    assert amount_usage(s.space, key, 100)["amounts"] == SERVICE_EXPECTED
    assert Decimal(EXPECTED[0]["used"]) == Decimal("1.234")


@pytest.mark.parametrize("key", KEYS)
def test_raw_gateway_amount_counts_only_against_tenant_allowance(key):
    s = seed(False)
    money_rows(s, usd_path="raw")
    assert amount_usage(s.space, key, 100)["amounts"] == (
        SERVICE_EXPECTED[:1] if key.startswith("platform_") else SERVICE_EXPECTED)


@pytest.mark.parametrize("key", KEYS)
def test_empty_zero_cap_remains_at_limit_without_inventing_a_currency_or_total(key):
    space = make_space("wp5-empty-amount-cap")
    assert amount_usage(space, key, 0) == {"used": None, "amounts": [], "percent": 100.0}
    assert amount_usage(space, key, None) == {"used": None, "amounts": [], "percent": None}


@pytest.mark.parametrize("key", KEYS)
def test_amount_warning_uses_worst_currency_without_a_false_cross_currency_limit(key):
    s = seed(False)
    money_rows(s)
    assert amount_usage(s.space, key, 10) == {"used": None, "percent": Decimal("99.9"), "amounts": [
        {"currency": "KWD", "used": "1.234", "remaining": "8.766", "percent": Decimal("12.3")},
        {"currency": "USD", "used": "9.99", "remaining": "0.01", "percent": Decimal("99.9")},
    ]}


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_campaign_creator_max_and_next_refusal_have_exact_rows_and_audit(native):
    s = seed(native)
    s.space.resource_limit_overrides = {"donation_campaigns": 1}
    s.space.save(update_fields=["resource_limit_overrides"])
    url = reverse("admin-donation-campaigns", kwargs={"makerspace_id": s.space.pk})
    first = s.client.post(url, {"name": "Roof fund", "slug": "roof"}, format="json")
    assert first.status_code == 201
    row = DonationCampaign.objects.get(makerspace=s.space)
    assert (row.name, row.currency, row.is_active) == ("Roof fund", "inr", True)
    before = list(DonationCampaign.objects.values()), list(AuditLog.objects.order_by("pk").values())
    with no_domain_writes():
        refused = s.client.post(url, {"name": "Excess fund", "slug": "excess"}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (409, "donation_campaigns_quota_reached")
    assert (list(DonationCampaign.objects.values()), list(AuditLog.objects.order_by("pk").values())) == before
    assert AuditLog.objects.filter(makerspace=s.space, action="donation.campaign_created").count() == 1
    detail = reverse("admin-donation-campaign", kwargs={"makerspace_id": s.space.pk, "pk": row.pk})
    archived = s.client.patch(detail, {"is_active": False}, format="json")
    assert archived.status_code == 200
    assert DonationCampaign.objects.get(pk=row.pk).is_active is False
    replacement = s.client.post(url, {"name": "Replacement", "slug": "replacement"}, format="json")
    assert replacement.status_code == 201
    before = list(DonationCampaign.objects.values()), list(AuditLog.objects.order_by("pk").values())
    with no_domain_writes():
        refused_restore = s.client.patch(detail, {"is_active": True}, format="json")
    assert (refused_restore.status_code, refused_restore.json()["code"]) == (409, "donation_campaigns_quota_reached")
    assert (list(DonationCampaign.objects.values()), list(AuditLog.objects.order_by("pk").values())) == before
    assert DonationCampaign.objects.filter(makerspace=s.space, is_active=True).count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_sheet_monthly_cap_cannot_block_single_existing_debt_settlement(native):
    s = seed(native)
    s.space.enabled_features += ["billing.collection_sheet"]
    s.space.resource_limit_overrides = {"collection_sheet_rows_monthly": 1}
    s.space.save(update_fields=["enabled_features", "resource_limit_overrides"])
    url = reverse("billing-collection-sheet", kwargs={"makerspace_id": s.space.pk})
    first = s.client.post(url, {"rows": [{"payment_id": s.payment.pk, "method": "cash", "reference": "WP5-SHEET"}]},
                          format="json")
    assert first.status_code == 200
    assert first.json()["summary"] == {"rows": 1, "recorded": 1, "awaiting_confirmation": 0, "failed": 0}
    assert ManualSettlement.objects.get(payment=s.payment).reference == "WP5-SHEET"
    kind, row, person = subject(s.space, "membership")
    payment = Payment.objects.create(makerspace=s.space, subject_type=kind, subject_id=row.pk,
        member=person, amount="9.99", currency="inr", created_by=s.actor, provider="unclaimed")
    before = tuple(list(m.objects.order_by("pk").values()) for m in (Payment, ManualSettlement, AuditLog))
    with no_domain_writes():
        refused = s.client.post(url, {"rows": [{"payment_id": payment.pk, "method": "cash"}]}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (409, "collection_sheet_rows_monthly_quota_reached")
    assert tuple(list(m.objects.order_by("pk").values()) for m in (Payment, ManualSettlement, AuditLog)) == before
    single = s.client.post(f"/api/v1/admin/makerspace/{s.space.pk}/payments/{payment.pk}/mark-offline",
                           settlement_payload(reference="WP5-EXISTING-DEBT"), format="json")
    assert single.status_code == 200
    assert Payment.objects.get(pk=payment.pk).status == "paid_offline"
    assert ManualSettlement.objects.get(payment=payment).reference == "WP5-EXISTING-DEBT"
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.collection_sheet_recorded").count() == 1

