"""With the notifications module off, money that could not be booked is mailed to the operator (decision 2464)."""
from types import SimpleNamespace
from unittest import mock

import pytest

from apps.payments import unbooked_money
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
READER = ("apps/payments/unbooked_money.py", "_tell_staff")


def test_unbooked_money_goes_to_the_operator_while_the_notifications_module_is_off():
    space = world("d13-unbooked-money", {"notifications"})
    money = SimpleNamespace(provider="stripe", kind="paid", amount_minor=100, currency="inr", reference="pi_d13")

    def answer():
        space.refresh_from_db()
        with mock.patch.object(unbooked_money, "_tell_operator") as told:
            unbooked_money._tell_staff(space, money)
        return "operator" if told.called else "staff"

    reader_cycle(space, "notifications", answer, expected_on="staff", expected_off="operator", readers={READER})
