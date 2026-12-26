"""persona-fx-borrowers F6: a walk-in cannot sign in, so a staff-raised charge to them takes a pay link."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.payments.models import PaymentClaim
from apps.payments.payment_rows_l5 import staff_flags
from tests.l5_local.helpers import dues, setup
from tests.l5_local.test_pay_links import _create

pytestmark = pytest.mark.django_db


def test_a_walk_ins_staff_raised_charge_takes_a_pay_link_and_an_account_still_does_not():
    space, manager, payer = setup("paylink-walkin", "billing.pay_links")
    account_charge = dues(space, payer)
    account_charge.created_by = manager
    account_charge.save(update_fields=["created_by"])
    assert not staff_flags(account_charge)["pay_link_available"]
    assert _create(space, manager, account_charge).json()["code"] == "pay_link_has_account"
    payer.is_walk_in = True
    payer.set_unusable_password()
    payer.save(update_fields=["is_walk_in", "password"])
    assert staff_flags(account_charge)["pay_link_available"]
    created = _create(space, manager, account_charge)
    assert created.status_code == 201, created.json()


def _walk_in_link(slug, *features):
    space, manager, payer = setup(slug, "billing.pay_links", *features)
    payer.is_walk_in = True
    payer.set_unusable_password()
    payer.save(update_fields=["is_walk_in", "password"])
    charge = dues(space, payer)
    charge.created_by = manager
    charge.save(update_fields=["created_by"])
    created = _create(space, manager, charge)
    assert created.status_code == 201, created.json()
    return payer, charge, created.json()["url"].rsplit("/", 1)[1]


def _claim(token, reference):
    return APIClient().post(f"/api/v1/public/pay/{token}/claim",
                            {"reference": reference, "paid_on": timezone.localdate().isoformat()}, format="json")


def test_the_walk_in_opens_the_link_and_claims_and_the_link_ends_with_the_account():
    from apps.accounts.transition_services import transition_walk_in_to_account

    payer, charge, token = _walk_in_link("paylink-open", "billing.offline_claims")
    shown = APIClient().get(f"/api/v1/public/pay/{token}")
    assert shown.status_code == 200, shown.json()
    assert shown.json()["amount"] == "100.00" and payer.username not in str(shown.json())
    claimed = _claim(token, "UTR777777777")
    assert claimed.status_code == 201, claimed.json()
    assert PaymentClaim.objects.get().payment_id == charge.pk
    transition_walk_in_to_account(payer, actor=None)
    assert APIClient().get(f"/api/v1/public/pay/{token}").status_code == 404
    assert _claim(token, "UTR888888888").status_code == 404


def test_a_walk_ins_checkout_returns_to_the_public_page(monkeypatch):
    from apps.payments.services import create_checkout_url
    from tests.payments.test_models import configured_settings
    from tests.return_helpers import enable_online_rail

    _payer, charge, token = _walk_in_link("paylink-checkout")
    enable_online_rail(charge.makerspace, "membership")
    configured_settings(charge.makerspace)
    asked = {}

    def session(_source, **params):
        asked.update(params)
        return {"id": "cs_walk_in", "url": "https://checkout.stripe.test/cs_walk_in"}

    monkeypatch.setattr("apps.payments.services_checkout.stripe_client.create_checkout_session", session)
    assert create_checkout_url(charge.pk, pay_link_token=token) == "https://checkout.stripe.test/cs_walk_in"
    assert "/pay/complete?attempt=" in asked["success_url"] and "/pay/complete?attempt=" in asked["cancel_url"]
