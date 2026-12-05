import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.serializers_mfa import MFACompletedSerializer
from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace
from apps.integrations.models import EmailLog
from tests.accounts.test_phone_auth_p8 import (
    LOGIN_CONFIRM, LOGIN_START, NUMBER, code_from, sms_on, verified_member,
)
from tests.bookings.admin_api_helpers import call, space as make_bookable_space
from tests.fixed_roles.helpers import staff_account
from tests.refusal_helpers_mod2b import refused
from tests.return_helpers import authenticated_client, make_space


pytestmark = pytest.mark.django_db
MISSING_ID = 2_147_483_647


@pytest.fixture
def staff_world():
    tenant = make_space("gate-order-1465")
    foreign = make_space("gate-order-1465-foreign")
    local = authenticated_client(staff_account(tenant, "gate-order-1465-local", "inventory_manager"))
    outsider = authenticated_client(staff_account(foreign, "gate-order-1465-outsider"))
    return tenant, foreign, local, outsider


@pytest.mark.parametrize("method, payload", [("get", None), ("patch", {"booking_lead_time_minutes": 90})])
def test_booking_rules_check_standing_and_module_before_refusing_action(staff_world, method, payload):
    tenant, _, local, outsider = staff_world
    bookable = make_bookable_space(tenant, booking_lead_time_minutes=60)
    manager = authenticated_client(staff_account(tenant, "gate-order-1465-booking", "booking_manager"))
    url = reverse("admin-bookable-space-booking-rules", args=[bookable.pk])
    missing_url = reverse("admin-bookable-space-booking-rules", args=[MISSING_ID])
    row = BookableSpace.objects.filter(pk=bookable.pk).values()
    before = row.get()
    audit_count = AuditLog.objects.filter(makerspace=tenant).count()

    refused(call(local, method, url, payload), 403, "permission_denied")
    hidden = refused(call(outsider, method, url, payload), 404, "not_found")
    missing = refused(call(outsider, method, missing_url, payload), 404, "not_found")
    assert hidden.content == missing.content
    assert row.get() == before
    assert AuditLog.objects.filter(makerspace=tenant).count() == audit_count

    allowed = call(manager, method, url, payload)
    assert allowed.status_code == 200, allowed.content
    expected_minutes = payload["booking_lead_time_minutes"] if payload else 60
    assert allowed.json()["booking_lead_time_minutes"] == expected_minutes
    assert row.get()["booking_lead_time_minutes"] == expected_minutes

    tenant.enabled_modules.remove("bookings")
    tenant.save(update_fields=["enabled_modules"])
    off = refused(call(local, method, url, payload), 404, "module_disabled")
    assert off.json()["module"] == "bookings"


def test_email_log_list_checks_standing_before_refusing_action(staff_world):
    tenant, foreign, local, outsider = staff_world
    manager = authenticated_client(staff_account(tenant, "gate-order-1465-mail"))
    log = EmailLog.objects.create(
        makerspace=tenant, to_email="local@example.test", subject="Local", status=EmailLog.Status.SENT,
    )
    EmailLog.objects.create(
        makerspace=foreign, to_email="foreign@example.test", subject="Foreign", status=EmailLog.Status.SENT,
    )
    url = reverse("admin-email-logs", args=[tenant.pk])
    missing_url = reverse("admin-email-logs", args=[MISSING_ID])

    refused(local.get(url), 403, "permission_denied")
    hidden = refused(outsider.get(url), 404, "not_found")
    missing = refused(outsider.get(missing_url), 404, "not_found")
    assert hidden.content == missing.content

    allowed = manager.get(url)
    assert allowed.status_code == 200, allowed.content
    assert [row["id"] for row in allowed.json()["results"]] == [log.pk]


@pytest.mark.parametrize("module", ["reports", "machine_service"])
def test_machine_service_report_checks_each_module_before_authority(staff_world, module):
    tenant, _, local, outsider = staff_world
    manager = authenticated_client(staff_account(tenant, "gate-order-1465-report"))
    url = reverse("admin-makerspace-machine-service-report", args=[tenant.pk])
    missing_url = reverse("admin-makerspace-machine-service-report", args=[MISSING_ID])
    enabled = sorted({*tenant.enabled_modules, "reports", "machine_service"})
    tenant.enabled_modules = [key for key in enabled if key != module]
    tenant.save(update_fields=["enabled_modules"])

    off = refused(local.get(url), 404, "module_disabled")
    assert off.json() == {
        "detail": f"{module} is turned off for this makerspace.",
        "code": "module_disabled",
        "module": module,
    }
    hidden = refused(outsider.get(url), 404, "not_found")
    missing = refused(outsider.get(missing_url), 404, "not_found")
    assert hidden.content == missing.content

    tenant.enabled_modules = enabled
    tenant.save(update_fields=["enabled_modules"])
    refused(local.get(url), 403, "permission_denied")
    allowed = manager.get(url)
    assert allowed.status_code == 200, allowed.content
    assert set(allowed.json()) == {"status_totals", "machines", "consumption", "failure_summary"}


def test_browser_phone_login_matches_completed_mfa_response(sms_on):  # noqa: F811
    user = verified_member("gate-order-1465-phone")
    user.display_name = "Phone member"
    user.phone = NUMBER
    user.save(update_fields=["display_name", "phone"])
    client = APIClient()
    start = client.post(LOGIN_START, {"phone": NUMBER}, format="json")
    assert start.status_code == 200, start.content
    response = client.post(LOGIN_CONFIRM, {"phone": NUMBER, "code": code_from(sms_on)}, format="json")

    assert response.status_code == 200, response.content
    body = response.json()
    assert set(body) == {"access", "surface", "user"}
    assert body["surface"] == "member"
    assert body["user"]["id"] == user.pk
    serializer = MFACompletedSerializer(data=body)
    assert serializer.is_valid(), serializer.errors
