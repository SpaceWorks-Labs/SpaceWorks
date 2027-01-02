"""backend-B22 F1 over HTTP: the way out of payment-overdue read-only is open, every other write is not."""
from unittest import mock

import pytest

from apps.managed_hosting.models import PlatformHostingBillingSettings
from apps.space_controls.models import SpaceControlState
from apps.space_controls.services_access import set_read_only, suspend
from tests.r2_superadmin_local.conftest import managed  # noqa: F401
from tests.r2_superadmin_local.helpers import REASON, api, superadmin
from tests.r2_superadmin_local.test_managed_hosting import invoice, world  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]
Source = SpaceControlState.ReadOnlySource


@pytest.fixture
def billed(world):  # noqa: F811
    world.settings.MANAGED_PLANS_ENABLED = True
    world.settings.MANAGED_BILLING_ONLINE_ENABLED = True
    row = PlatformHostingBillingSettings.load()
    row.provider = "stripe"
    row.set_secret("stripe_secret_key", "sk_test_x")
    row.set_secret("stripe_webhook_secret", "whsec_x")  # without it no page opens (decision 2274)
    row.save()
    world.row = invoice(world)
    world.base = f"/api/v1/admin/makerspace/{world.lab.pk}/hosting-invoices"
    return world


def pay(world):  # noqa: F811
    with mock.patch("stripe.checkout.Session.create", return_value={"id": "cs_1", "url": "https://pay.test/cs_1"}):
        return api(world.boss).post(f"{world.base}/{world.row.pk}/checkout", {}, format="json")


def test_an_overdue_space_pays_online_and_nothing_else_opens(billed):
    set_read_only(None, billed.lab.pk, "Pay the invoice.", source=Source.PAYMENT_OVERDUE)
    response = pay(billed)
    assert (response.status_code, response.json()) == (200, {"url": "https://pay.test/cs_1"})
    contacts = api(billed.boss).patch(billed.base, {"invoice_id": billed.row.pk, "billing_contact_ids": []},
                                      format="json")
    product = api(billed.boss).post(f"/api/v1/admin/makerspace/{billed.lab.pk}/inventory",
                                    {"name": "Saw", "total_quantity": 1, "available_quantity": 1}, format="json")
    for refused in (contacts, product):
        assert (refused.status_code, refused.json()["code"]) == (423, "space_read_only")


def test_manually_read_only_space_stays_refused(billed):
    set_read_only(superadmin("b22-root"), billed.lab.pk, REASON, source=Source.MANUAL)
    assert pay(billed).status_code == 423


def test_paused_space_stays_refused(billed):
    suspend(superadmin("b22-root"), billed.lab.pk, REASON)
    assert pay(billed).status_code in {404, 423}
    billed.row.refresh_from_db()
    assert billed.row.provider_session_id == ""
