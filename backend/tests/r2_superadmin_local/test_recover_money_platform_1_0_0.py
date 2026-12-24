"""RECOVER-MONEY (decision 1217): managed-hosting platform money routes refuse every non-superadmin with an exact code.

The earlier sweep sent an empty body and accepted any of (403, 404). Here each route gets a VALID body: the superadmin
control succeeds first on a fresh object (so the refusal is the ROLE and nothing else), the space's own manager and a
plain member are refused with exactly 403 permission_denied, a signed-out caller with exactly 401, and the refused
calls leave the row and the audit log as they were.
"""
from datetime import date

import pytest

from apps.audit.models import AuditLog
from apps.managed_hosting import billing
from apps.managed_hosting.models import HostingPlan, PlatformHostingBillingSettings

from .helpers import api, manager, member, space, superadmin

pytestmark = pytest.mark.django_db
PLATFORM = "/api/v1/admin/platform"
DENIED, ANON = (403, "permission_denied"), (401, "not_authenticated")


def _code(response):
    body = response.json() if response.content else {}
    return response.status_code, body.get("code") if isinstance(body, dict) else None


@pytest.fixture
def world(plans_on):
    lab = space("rcm-host")
    plan = HostingPlan.objects.create(key="rcm-plan", name="RCM plan", limits={"members": 5}, allowed_modules=["events"])
    invoice = billing.create_invoice(superadmin("rcm-host-bill"), {
        "makerspace_id": lab.pk, "amount_minor": 5000, "currency": "usd", "description": "Hosting", "due_on": date.today()})
    return type("World", (), dict(lab=lab, root=superadmin("rcm-host-root"), boss=manager(lab), someone=member(lab),
                                  plan=plan, invoice=invoice))


def _cases(world):
    pay = {"method": "bank_transfer", "reference": "RCM-TX-1", "received_on": date.today().isoformat()}
    return {
        "hosting-plans POST": ("post", f"{PLATFORM}/hosting-plans",
                               {"key": "rcm-two", "name": "Two", "price_minor": 0, "limits": {"members": 9}, "allowed_modules": []}, 201),
        "hosting-plan PATCH": ("patch", f"{PLATFORM}/hosting-plans/{world.plan.pk}", {"name": "Renamed"}, 200),
        "hosting-billing-settings PATCH": ("patch", f"{PLATFORM}/hosting-billing-settings", {"grace_days": 7}, 200),
        "hosting-invoices POST": ("post", f"{PLATFORM}/hosting-invoices", {
            "makerspace_id": world.lab.pk, "amount_minor": 100, "currency": "usd", "description": "x",
            "due_on": date.today().isoformat()}, 201),
        "hosting-invoice-payment POST": ("post", f"{PLATFORM}/hosting-invoices/{world.invoice.pk}/record-payment", pay, 200),
        "space-plan-bulk POST": ("post", f"{PLATFORM}/spaces/plan-bulk",
                                 {"makerspace_ids": [world.lab.pk], "plan_id": world.plan.pk}, 200),
    }


@pytest.mark.parametrize("name", ["hosting-plans POST", "hosting-plan PATCH", "hosting-billing-settings PATCH",
                                  "hosting-invoices POST", "hosting-invoice-payment POST", "space-plan-bulk POST"])
def test_platform_money_route_is_superadmin_only_with_a_valid_body(world, name):
    method, url, body, ok = _cases(world)[name]
    audits, plans = AuditLog.objects.count(), HostingPlan.objects.count()
    invoice_status = type(world.invoice).objects.get(pk=world.invoice.pk).status
    seen = {who: _code(getattr(api(person), method)(url, body, format="json"))
            for who, person in (("space manager", world.boss), ("member", world.someone), ("signed out", None))}
    assert seen == {"space manager": DENIED, "member": DENIED, "signed out": ANON}, seen
    assert (AuditLog.objects.count(), HostingPlan.objects.count()) == (audits, plans)
    assert type(world.invoice).objects.get(pk=world.invoice.pk).status == invoice_status
    assert PlatformHostingBillingSettings.load().grace_days != 7 or name != "hosting-billing-settings PATCH"
    control = getattr(api(world.root), method)(url, body, format="json")
    assert control.status_code == ok, control.content
