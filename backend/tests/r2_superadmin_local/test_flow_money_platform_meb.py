"""MONEY-EVT-B (decisions 1226/1231): limits on a suspended space and hosting invoice checkout.

Only the superadmin can change space limits, including during suspension under the audited bypass (#195).
Suspension still blocks admitted Space Managers from writing. The invoice's own Space Manager can open
checkout. A lower role gets 403, another space's manager gets 404, and signed-out callers get 401.
Each refusal leaves the Stripe boundary untouched.
"""
from datetime import timedelta
from unittest.mock import Mock

import pytest
import stripe
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models_staff_invitations import StaffInvitation
from apps.audit.models import AuditLog
from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
from tests.accounts.account_factories import make_staff
from tests.stage4.helpers import bearer_client

from .helpers import REASON, api, control, manager, member, space, superadmin

pytestmark = pytest.mark.django_db


def sdk_session(values):
    """A real SDK object: it has no dict methods."""
    return stripe.checkout.Session.construct_from(values, "sk_test_unused")


def _code(response):
    body = response.json() if response.content else {}
    return response.status_code, body.get("code") if isinstance(body, dict) else None


def test_a_suspended_spaces_limits_are_refused_to_everyone_until_unsuspended_then_set_by_the_superadmin(plans_on):
    lab = space("meb-limits")
    root = superadmin("meb-limits-root")
    boss, borrower = manager(lab), member(lab)
    url = reverse("admin-space-limits", args=[lab.pk])
    missing_url = reverse("admin-space-limits", args=[2**31 - 1])
    body = {"overrides": {"members": 7}}
    assert control(root, lab, "suspend", {"reason": REASON}).status_code == 200

    # Decisions 1283/1294 and 1333: an admitted manager gets 423 on a real staff write.
    staff_url = reverse("admin-staff-roles", kwargs={"makerspace_id": lab.pk})
    blocked = api(boss).post(staff_url, {"email": "new@example.test", "roles": ["inventory_manager"]}, format="json")
    assert (blocked.status_code, blocked.json()) == (423, {
        "detail": "This space is paused by the platform operator.",
        "code": "space_suspended",
    })
    assert not StaffInvitation.objects.filter(makerspace=lab).exists()

    audits = AuditLog.objects.filter(action="space_control.limits_changed").count()
    # The platform route conceals the target from authenticated callers without platform authority.
    for person in (boss, borrower):
        client = api(person)
        response = client.put(url, body, format="json")
        missing = client.put(missing_url, body, format="json")
        expected = (404, {"detail": "Not found.", "code": "not_found"})
        assert (response.status_code, response.json()) == expected
        assert (missing.status_code, missing.json()) == expected
        assert response.content == missing.content

    signed_out = api().put(url, body, format="json")
    assert (signed_out.status_code, signed_out.json()) == (401, {
        "detail": "Authentication credentials were not provided.",
        "code": "not_authenticated",
    })
    lab.refresh_from_db()
    assert lab.resource_limit_overrides == {} and AuditLog.objects.filter(action="space_control.limits_changed").count() == audits

    # Decision 195: JWT authentication confirms and audits the bypass. The managed fixture requires a Host.
    root_client = bearer_client(root, recent=True)
    root_client.defaults["HTTP_HOST"] = "localhost"
    paused_write = root_client.put(url, {"overrides": {"members": 6}}, format="json")
    assert paused_write.status_code == 200, paused_write.content
    assert [row for row in paused_write.json()["rows"] if row["key"] == "members"] == [{
        "key": "members", "label": "members", "unit": "count", "area": "people",
        "group": "membership", "module": "membership", "platform_default": None,
        "effective": 6, "source": "override", "override": 6, "has_override": True,
        "used": 1, "suggested": plans_on.MANAGED_RESOURCE_LIMITS.get("members"),
    }]
    lab.refresh_from_db()
    assert lab.lifecycle_state == lab.LifecycleState.SUSPENDED
    assert lab.resource_limit_overrides == {"members": 6}
    bypass = AuditLog.objects.get(action="space_control.superadmin_bypass", makerspace=lab)
    assert bypass.actor == root
    assert bypass.meta == {"bypass_space_control": "suspended", "path": "admin-space-limits"}
    assert AuditLog.objects.filter(action="space_control.limits_changed", makerspace=lab).count() == audits + 1

    unsuspended = control(root, lab, "unsuspend", {})
    assert (unsuspended.status_code, unsuspended.json()["state"]) == (200, "active")
    done = root_client.put(url, body, format="json")
    assert done.status_code == 200, done.content
    assert next(row for row in done.json()["rows"] if row["key"] == "members")["override"] == 7
    lab.refresh_from_db()
    assert lab.resource_limit_overrides == {"members": 7}
    assert AuditLog.objects.filter(action="space_control.limits_changed", makerspace=lab).count() == audits + 2


@pytest.fixture
def invoice_world(plans_on, settings, monkeypatch):
    settings.MANAGED_BILLING_ONLINE_ENABLED = True
    settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider = "stripe"
    cfg.set_secret("stripe_secret_key", "sk_meb")
    cfg.set_secret("stripe_webhook_secret", "whsec_test")
    cfg.save()
    lab, other = space("meb-invoice"), space("meb-invoice-other")
    invoice = HostingInvoice.objects.create(
        number="MEB-1", makerspace=lab, makerspace_id_snapshot=lab.pk, makerspace_name=lab.name, description="Hosting",
        amount_minor=100, currency="INR", due_on=timezone.localdate() + timedelta(days=3))
    create = Mock(return_value={"id": "cs_meb", "url": "https://pay.invalid/meb"})
    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", Mock(return_value=sdk_session({"status": "open", "url": "https://pay.invalid/meb"})))
    return lab, other, invoice, create


def test_the_hosting_invoice_checkout_opens_for_the_spaces_manager_and_refuses_every_other_actor_exactly(invoice_world):
    lab, other, invoice, create = invoice_world
    url = reverse("admin-makerspace-hosting-invoice-checkout", args=[lab.pk, invoice.pk])
    people = {"inventory manager": make_staff(lab, username="meb-inv", role_slug="inventory_manager"),
              "member": member(lab), "another space's manager": manager(other), "signed out": None}
    seen = {who: _code(api(person).post(url)) for who, person in people.items()}
    assert seen == {"inventory manager": (403, "permission_denied"), "member": (403, "permission_denied"),
                    "another space's manager": (404, "not_found"), "signed out": (401, "not_authenticated")}, seen
    assert create.call_count == 0 and HostingInvoice.objects.get(pk=invoice.pk).provider_session_id == ""
    opened = api(manager(lab)).post(url)  # home control: the space's own manager
    assert opened.status_code == 200 and opened.json() == {"url": "https://pay.invalid/meb"}
    assert create.call_count == 1


def test_the_hosting_invoice_checkout_hides_a_foreign_space_and_invoice_exactly_like_a_missing_one(invoice_world):
    """Tenancy with a home control (1215, 1232): another space's manager addressing this space's real invoice gets the
    bytes a missing space gets, and the home manager addressing a missing invoice gets 404 as well; only the home
    manager on the real invoice passes. Refusals open no session."""
    lab, other, invoice, create = invoice_world
    foreign_manager, home_manager = manager(other), manager(lab)
    real = api(foreign_manager).post(reverse("admin-makerspace-hosting-invoice-checkout", args=[lab.pk, invoice.pk]))
    no_space = api(foreign_manager).post(reverse("admin-makerspace-hosting-invoice-checkout", args=[2147483647, invoice.pk]))
    assert _code(real) == _code(no_space) == (404, "not_found") and real.content == no_space.content
    # An invoice of another space addressed under the home space is a missing invoice, equal to a nonexistent id.
    foreign_invoice = HostingInvoice.objects.create(
        number="MEB-2", makerspace=other, makerspace_id_snapshot=other.pk, makerspace_name=other.name, description="Hosting",
        amount_minor=100, currency="INR", due_on=timezone.localdate() + timedelta(days=3))
    theirs = api(home_manager).post(reverse("admin-makerspace-hosting-invoice-checkout", args=[lab.pk, foreign_invoice.pk]))
    nobody = api(home_manager).post(reverse("admin-makerspace-hosting-invoice-checkout", args=[lab.pk, 2147483647]))
    assert _code(theirs) == _code(nobody) == (404, "not_found") and theirs.content == nobody.content
    assert create.call_count == 0
    home = api(home_manager).post(reverse("admin-makerspace-hosting-invoice-checkout", args=[lab.pk, invoice.pk]))
    assert home.status_code == 200 and create.call_count == 1
