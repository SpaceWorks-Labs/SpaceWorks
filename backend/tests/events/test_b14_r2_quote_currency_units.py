"""B14 r2 F4 without a database: when a quote is outdated, and that no charge is raised for one."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import resolve, reverse

from apps.events import quote_currency, service_payments


def quoted(amount, currency):
    return SimpleNamespace(quoted_amount=Decimal(amount), quoted_currency=currency)


@pytest.mark.parametrize("amount, currency, outdated", [
    ("500", "inr", True), ("500", "usd", False), ("0", "inr", False), ("500", "", False),
])
def test_a_quote_is_outdated_only_when_money_was_quoted_in_another_currency(amount, currency, outdated):
    assert quote_currency.quote_outdated(quoted(amount, currency), "usd") is outdated


def test_no_charge_is_raised_for_an_outdated_quote(monkeypatch):
    noted = []
    monkeypatch.setattr("apps.events.judging.deposits.raise_deposit", lambda registration, actor: None)
    monkeypatch.setattr(service_payments, "registration_amount", lambda registration: registration.quoted_amount)
    monkeypatch.setattr(service_payments, "charge_tracking_enabled", lambda makerspace, domain: True)
    monkeypatch.setattr(service_payments, "quote_outdated", lambda registration: True)
    monkeypatch.setattr(service_payments, "_charged", lambda registration: False)
    monkeypatch.setattr(service_payments, "record_outdated", lambda registration, actor: noted.append(registration))
    registration = quoted("500", "inr")
    vars(registration).update(event=SimpleNamespace(makerspace=1), member=object(), is_crew=False)
    assert service_payments.create_for_registered_registration(registration, "staff") is None
    assert noted == [registration]


def test_the_requote_route_resolves():
    match = resolve(reverse("admin-event-registration-requote", args=[1]))
    assert match.url_name == "admin-event-registration-requote"


def test_the_requote_command_is_declared():
    from apps.events.services_capabilities import COMMAND_CAPABILITIES

    assert COMMAND_CAPABILITIES["services_requote.requote_registration"][:2] == (
        "@authority:complete_source", "events")
