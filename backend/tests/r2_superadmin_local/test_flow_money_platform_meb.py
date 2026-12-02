"""MONEY-EVT-B (decision 1226): space limits on a closed space, and who may open a hosting invoice checkout.

Space limits are a platform act on the space ROW, not a tenant write, so a suspended space still takes them (superadmin only,
audited, one revision per call). The hosting invoice checkout is the PAYER's act: the Space Manager of the invoice's own
space opens it; the same call from a lower role is refused with exactly 403, from another space with exactly 404, signed out
with exactly 401, and the provider is never called for any refusal. Stripe is the replaced boundary, in test mode.
"""
from datetime import timedelta
from unittest.mock import Mock

import pytest
import stripe
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
from tests.accounts.account_factories import make_staff

from .helpers import REASON, api, control, manager, member, space, superadmin

pytestmark = pytest.mark.django_db


def _code(response):
    body = response.json() if response.content else {}
    return response.status_code, body.get("code") if isinstance(body, dict) else None


def test_a_suspended_spaces_limits_are_refused_to_everyone_until_unsuspended_then_set_by_the_superadmin(plans_on):
    lab = space("meb-limits")
    root = superadmin("meb-limits-root")
    url = reverse("admin-space-limits", args=[lab.pk])
    body = {"overrides": {"members": 7}}
    assert control(root, lab, "suspend", {"reason": REASON}).status_code == 200
    audits = AuditLog.objects.filter(action="space_control.limits_changed").count()
    seen = {who: _code(api(person).put(url, body, format="json"))
            for who, person in (("manager", manager(lab)), ("member", member(lab)), ("signed out", None))}
    # The suspended-space gate answers before the role check: the space's own people get a typed 423, and a signed-out
    # caller cannot even learn the space exists (404), which is stricter than the active-space 403/401.
    assert seen == {"manager": (423, "space_suspended"), "member": (423, "space_suspended"),
                    "signed out": (404, "not_found")}, seen
    lab.refresh_from_db()
    assert lab.resource_limit_overrides == {} and AuditLog.objects.filter(action="space_control.limits_changed").count() == audits

    # Decision #185 ("a suspended space refuses every surface; unblocking restores everything"): even the superadmin's
    # limits write is the typed 423 until the space is unsuspended; then the same call is the home control.
    blocked = api(root).put(url, body, format="json")
    assert _code(blocked) == (423, "space_suspended")
    lab.refresh_from_db()
    assert lab.resource_limit_overrides == {} and AuditLog.objects.filter(action="space_control.limits_changed").count() == audits
    assert control(root, lab, "unsuspend", {}).status_code == 200
    done = api(root).put(url, body, format="json")
    assert done.status_code == 200
    lab.refresh_from_db()
    assert lab.resource_limit_overrides == {"members": 7}
    assert AuditLog.objects.filter(action="space_control.limits_changed", makerspace=lab).count() == audits + 1


@pytest.fixture
def invoice_world(plans_on, settings, monkeypatch):
    settings.MANAGED_BILLING_ONLINE_ENABLED = True
    settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider = "stripe"
    cfg.set_secret("stripe_secret_key", "sk_meb")
    cfg.save()
    lab, other = space("meb-invoice"), space("meb-invoice-other")
    invoice = HostingInvoice.objects.create(
        number="MEB-1", makerspace=lab, makerspace_id_snapshot=lab.pk, makerspace_name=lab.name, description="Hosting",
        amount_minor=100, currency="INR", due_on=timezone.localdate() + timedelta(days=3))
    create = Mock(return_value={"id": "cs_meb", "url": "https://pay.invalid/meb"})
    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", Mock(return_value={"status": "open", "url": "https://pay.invalid/meb"}))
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
