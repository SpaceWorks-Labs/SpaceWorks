"""FLOW-PLATFORM: hosting plans, plan assignment and invoices edited in every state (decision 1123).

Plan: active / inactive. Space: hosted / own. Assignment: present / absent. Invoice: open / paid / void.
Every refusal must change nothing and write no audit row.
"""
from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.managed_hosting.hosting_type import HOSTED, OWN, set_type
from apps.managed_hosting.models import (HostingInvoice, HostingInvoiceReceipt, HostingPlan, PlatformHostingBillingSettings,
                                         SpacePlanAssignment)

from .helpers import api, space, superadmin

pytestmark = pytest.mark.django_db
PLATFORM = "/api/v1/admin/platform"


@pytest.fixture
def on(managed):
    managed.MANAGED_PLANS_ENABLED = True
    return managed


@pytest.fixture
def root(on):
    return api(superadmin())


def _hosted(slug):
    lab = space(slug)
    set_type(superadmin(f"{slug}-root"), lab, HOSTED)
    return lab


def _own(slug):
    lab = space(slug)
    set_type(superadmin(f"{slug}-root"), lab, OWN)  # under a platform domain a new space defaults to hosted
    return lab


def _audited(action):
    return AuditLog.objects.filter(action=action).count()


def _invoice(lab, status=HostingInvoice.Status.OPEN):
    return HostingInvoice.objects.create(
        number=f"SWH-2026-{HostingInvoice.objects.count() + 1:05d}", makerspace=lab, makerspace_id_snapshot=lab.pk,
        makerspace_name=lab.name, description="Hosting", amount_minor=1000, currency="USD",
        due_on=date.today() + timedelta(days=5), status=status,
        paid_at=timezone.now() if status == HostingInvoice.Status.PAID else None,
        voided_at=timezone.now() if status == HostingInvoice.Status.VOID else None,
        void_reason="Raised in error" if status == HostingInvoice.Status.VOID else "")


def test_every_plan_route_is_a_404_while_plans_are_switched_off(managed):
    managed.MANAGED_PLANS_ENABLED = False
    client = api(superadmin())
    assert client.post(PLATFORM + "/hosting-plans", {"key": "p", "name": "P"}, format="json").status_code == 404
    assert not HostingPlan.objects.exists()
    assert client.patch(PLATFORM + "/hosting-billing-settings", {"grace_days": 3}, format="json").status_code == 404


def test_a_plan_key_is_unique_and_a_bad_limit_changes_nothing(root):
    assert root.post(PLATFORM + "/hosting-plans", {"key": "dup", "name": "One", "price_minor": 0}, format="json").status_code == 201
    assert root.post(PLATFORM + "/hosting-plans", {"key": "dup", "name": "Two", "price_minor": 0}, format="json").status_code == 400
    assert root.post(PLATFORM + "/hosting-plans", {"key": "x", "name": "X", "price_minor": 0, "limits": {"nope": 1}},
                     format="json").status_code == 400
    assert HostingPlan.objects.count() == 1 and _audited("managed_hosting.plan_created") == 1


@pytest.mark.parametrize("active", [True, False])
def test_a_plan_is_editable_active_or_inactive_and_an_unknown_one_is_a_404(root, active):
    plan = HostingPlan.objects.create(key=f"p-{active}", name="Plan", is_active=active)
    ok = root.patch(f"{PLATFORM}/hosting-plans/{plan.pk}", {"name": "Renamed"}, format="json")
    assert ok.status_code == 200
    plan.refresh_from_db()
    assert plan.name == "Renamed" and plan.is_active is active  # an edit never flips the active flag by itself
    assert _audited("managed_hosting.plan_updated") == 1
    assert root.patch(f"{PLATFORM}/hosting-plans/999999", {"name": "x"}, format="json").status_code == 404


def test_only_an_active_plan_can_be_assigned_and_only_to_a_hosted_space(root):
    active = HostingPlan.objects.create(key="act", name="Active")
    retired = HostingPlan.objects.create(key="old", name="Old", is_active=False)
    hosted, own = _hosted("plan-hosted"), _own("plan-own")
    assert root.put(f"{PLATFORM}/spaces/{hosted.pk}/plan", {"plan_id": retired.pk}, format="json").status_code == 400
    refused = root.put(f"{PLATFORM}/spaces/{own.pk}/plan", {"plan_id": active.pk}, format="json")
    assert refused.status_code == 400 and "hosting_type" in refused.json()  # validation error on an own space, not a 403
    assert not SpacePlanAssignment.objects.exists() and _audited("managed_hosting.plan_assigned") == 0
    assert root.put(f"{PLATFORM}/spaces/{hosted.pk}/plan", {"plan_id": active.pk, "trial_days": 400},
                    format="json").status_code == 400
    assert root.put(f"{PLATFORM}/spaces/{hosted.pk}/plan", {"plan_id": active.pk}, format="json").status_code == 200
    assert SpacePlanAssignment.objects.get().plan_id == active.pk
    assert root.put(f"{PLATFORM}/spaces/999999/plan", {"plan_id": active.pk}, format="json").status_code == 404


def test_removing_a_plan_is_idempotent_and_audits_only_a_real_removal(root):
    plan = HostingPlan.objects.create(key="rm", name="Remove")
    lab = _hosted("plan-remove")
    assert root.delete(f"{PLATFORM}/spaces/{lab.pk}/plan").status_code == 204  # nothing assigned yet
    assert _audited("managed_hosting.plan_removed") == 0
    root.put(f"{PLATFORM}/spaces/{lab.pk}/plan", {"plan_id": plan.pk}, format="json")
    assert root.delete(f"{PLATFORM}/spaces/{lab.pk}/plan").status_code == 204
    assert root.delete(f"{PLATFORM}/spaces/{lab.pk}/plan").status_code == 204
    assert not SpacePlanAssignment.objects.exists() and _audited("managed_hosting.plan_removed") == 1
    assert root.delete(f"{PLATFORM}/spaces/999999/plan").status_code == 404


def test_a_bulk_plan_assignment_with_one_own_space_assigns_nobody(root):
    plan = HostingPlan.objects.create(key="bulk", name="Bulk")
    good, own = _hosted("bulk-good"), _own("bulk-own")
    response = root.post(PLATFORM + "/spaces/plan-bulk", {"makerspace_ids": [good.pk, own.pk], "plan_id": plan.pk},
                         format="json")
    assert response.status_code == 409 and response.json()["failed_id"] == own.pk
    assert not SpacePlanAssignment.objects.exists()
    ok = root.post(PLATFORM + "/spaces/plan-bulk", {"makerspace_ids": [good.pk], "plan_id": plan.pk}, format="json")
    assert ok.status_code == 200 and SpacePlanAssignment.objects.count() == 1
    assert root.post(PLATFORM + "/spaces/plan-bulk", {"makerspace_ids": [good.pk, good.pk], "plan_id": plan.pk},
                     format="json").status_code == 400


def _invoice_body(lab, **fields):
    return {"makerspace_id": lab.pk, "amount_minor": 1500, "currency": "usd", "description": "Hosting June",
            "due_on": str(date.today() + timedelta(days=14)), **fields}


def test_an_invoice_is_raised_only_for_a_hosted_space(root):
    own = _own("inv-own")
    refused = root.post(PLATFORM + "/hosting-invoices", _invoice_body(own), format="json")
    assert (refused.status_code, refused.data["hosting_type"].code) == (400, "own_space")
    assert not HostingInvoice.objects.exists() and _audited("managed_hosting.invoice_created") == 0
    lab = _hosted("inv-hosted")
    raised = root.post(PLATFORM + "/hosting-invoices", _invoice_body(lab), format="json")
    assert (raised.status_code, raised.data.get("code")) == (201, None)
    zero = root.post(PLATFORM + "/hosting-invoices", _invoice_body(lab, amount_minor=0), format="json")
    assert (zero.status_code, [error.code for error in zero.data["amount_minor"]]) == (400, ["min_value"])
    missing = root.post(PLATFORM + "/hosting-invoices", _invoice_body(lab, makerspace_id=999999), format="json")
    assert (missing.status_code, missing.data["makerspace_id"].code) == (400, "invalid")
    assert HostingInvoice.objects.count() == 1 and _audited("managed_hosting.invoice_created") == 1


@pytest.mark.parametrize("status", [s.value for s in HostingInvoice.Status])
def test_a_payment_is_recorded_only_against_an_open_invoice(root, status):
    invoice = _invoice(_hosted(f"pay-{status}"), status)
    body = {"method": "bank_transfer", "reference": "TX-1", "received_on": str(date.today())}
    response = root.post(f"{PLATFORM}/hosting-invoices/{invoice.pk}/record-payment", body, format="json")
    invoice.refresh_from_db()
    if status == HostingInvoice.Status.OPEN:
        assert response.status_code == 200 and invoice.status == HostingInvoice.Status.PAID
        assert HostingInvoiceReceipt.objects.filter(invoice=invoice).count() == 1
        assert _audited("managed_hosting.invoice_paid") == 1
    else:
        assert response.status_code == 409 and response.json()["code"] == "invoice_not_open"
        assert invoice.status == status and not HostingInvoiceReceipt.objects.exists()
        assert _audited("managed_hosting.invoice_paid") == 0


@pytest.mark.parametrize("status", [s.value for s in HostingInvoice.Status])
def test_an_invoice_is_voided_only_while_open_and_with_a_reason(root, status):
    invoice = _invoice(_hosted(f"void-{status}"), status)
    url = f"{PLATFORM}/hosting-invoices/{invoice.pk}/void"
    assert root.post(url, {"reason": "x"}, format="json").status_code == 400  # reason too short
    response = root.post(url, {"reason": "Raised in error"}, format="json")
    invoice.refresh_from_db()
    if status == HostingInvoice.Status.OPEN:
        assert response.status_code == 200 and invoice.status == HostingInvoice.Status.VOID
        assert _audited("managed_hosting.invoice_voided") == 1
    else:
        assert response.status_code == 409 and invoice.status == status
        assert _audited("managed_hosting.invoice_voided") == 0


def test_an_unknown_invoice_is_a_404_for_payment_and_void(root):
    assert root.post(f"{PLATFORM}/hosting-invoices/999999/void", {"reason": "nope nope"}, format="json"
                     ).status_code == 404
    assert root.post(f"{PLATFORM}/hosting-invoices/999999/record-payment",
                     {"method": "cash", "reference": "r", "received_on": str(date.today())}, format="json"
                     ).status_code == 404


def test_billing_settings_change_is_audited_and_a_bad_value_changes_nothing(root):
    assert root.patch(PLATFORM + "/hosting-billing-settings", {"grace_days": 9}, format="json").status_code == 200
    assert PlatformHostingBillingSettings.load().grace_days == 9
    assert _audited("managed_hosting.billing_settings_updated") == 1
    assert root.patch(PLATFORM + "/hosting-billing-settings", {"grace_days": "soon"}, format="json"
                      ).status_code == 400
    assert PlatformHostingBillingSettings.load().grace_days == 9 and _audited("managed_hosting.billing_settings_updated") == 1


@pytest.mark.parametrize("status", [s.value for s in HostingInvoice.Status])
def test_a_checkout_opens_only_for_an_open_invoice(settings, monkeypatch, status):
    from unittest.mock import Mock

    import stripe

    from apps.managed_hosting import online
    from apps.space_controls.errors import SpaceControlConflict

    settings.MANAGED_PLANS_ENABLED, settings.MANAGED_BILLING_ONLINE_ENABLED = True, True
    settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider = "stripe"
    cfg.set_secret("stripe_secret_key", "sk_flow_platform")
    cfg.set_secret("stripe_webhook_secret", "whsec_test")
    cfg.save()
    create = Mock(return_value={"id": "cs_flow", "url": "https://pay.invalid/flow"})
    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    lab = space(f"checkout-{status}")
    invoice = _invoice(lab, status)
    if status == HostingInvoice.Status.OPEN:
        assert online.start_checkout(lab.pk, invoice.pk) == "https://pay.invalid/flow"
        invoice.refresh_from_db()
        assert invoice.provider_session_id == "cs_flow"
    else:
        with pytest.raises(SpaceControlConflict):
            online.start_checkout(lab.pk, invoice.pk)
        invoice.refresh_from_db()
        assert create.call_count == 0 and invoice.provider_session_id == ""


@pytest.mark.parametrize("status", [s.value for s in HostingInvoice.Status])
def test_a_space_manager_chooses_billing_contacts_in_any_invoice_status_but_only_authorized_ones(on, status):
    from tests.fixed_roles.helpers import staff_account

    lab = space(f"contacts-{status}")
    manager = staff_account(lab, f"contacts-manager-{status}", "space_manager")
    outsider = staff_account(space(f"contacts-other-{status}"), f"contacts-outsider-{status}", "space_manager")
    invoice = _invoice(lab, status)
    url = f"/api/v1/admin/makerspace/{lab.pk}/hosting-invoices"
    client = api(manager)
    ok = client.patch(url, {"invoice_id": invoice.pk, "billing_contact_ids": [manager.pk]}, format="json")
    assert ok.status_code == 200, ok.content
    invoice.refresh_from_db()
    assert invoice.billing_contact_ids == [manager.pk] and _audited("managed_hosting.billing_contacts_updated") == 1
    refused = client.patch(url, {"invoice_id": invoice.pk, "billing_contact_ids": [outsider.pk]}, format="json")
    assert refused.status_code == 400
    invoice.refresh_from_db()
    assert invoice.billing_contact_ids == [manager.pk] and _audited("managed_hosting.billing_contacts_updated") == 1


def test_billing_contacts_are_closed_to_a_foreign_space_a_foreign_invoice_and_a_plain_member(on):
    from tests.fixed_roles.helpers import staff_account

    from .helpers import member

    lab, other = space("contacts-home"), space("contacts-away")
    manager = staff_account(lab, "contacts-home-manager", "space_manager")
    foreign_invoice = _invoice(other)
    client = api(manager)
    own = f"/api/v1/admin/makerspace/{lab.pk}/hosting-invoices"
    assert client.patch(own, {"invoice_id": foreign_invoice.pk, "billing_contact_ids": [manager.pk]}, format="json"
                        ).status_code == 404  # another space's invoice id never resolves here
    away = client.patch(f"/api/v1/admin/makerspace/{other.pk}/hosting-invoices",
                        {"invoice_id": foreign_invoice.pk, "billing_contact_ids": [manager.pk]}, format="json")
    assert (away.status_code, away.json()["code"]) == (404, "not_found")  # no standing in that space: 404 (733/1204)
    plain = api(member(lab, "contacts-plain"))
    denied = plain.patch(own, {"invoice_id": foreign_invoice.pk, "billing_contact_ids": [1]}, format="json")
    assert (denied.status_code, denied.json()["code"]) == (403, "permission_denied")  # standing, lacks the action
    foreign_invoice.refresh_from_db()
    assert foreign_invoice.billing_contact_ids == [] and _audited("managed_hosting.billing_contacts_updated") == 0
