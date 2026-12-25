"""persona-fx-borrowers F6: a walk-in cannot sign in, so a staff-raised charge to them takes a pay link."""

import pytest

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
