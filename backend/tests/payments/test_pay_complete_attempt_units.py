"""persona-fx-public r3 F1: each account-less checkout returns with an id of ITS charge (database-free)."""

from django.test import override_settings

from apps.payments import checkout_coordination  # noqa: F401  (imports cleanly beside pay_links)
from apps.payments.pay_links import checkout_attempt, checkout_return_url, completion_url


@override_settings(PUBLIC_APP_BASE_URL="https://app.example")
def test_the_return_address_names_the_charge_without_its_number():
    first, second = completion_url(41), completion_url(42)
    assert first.startswith("https://app.example/pay/complete?attempt=") and first != second
    assert checkout_attempt(41) == checkout_attempt(41) and len(checkout_attempt(41)) == 24
    assert completion_url() == "https://app.example/pay/complete"


def test_the_outcome_joins_an_address_with_or_without_a_query():
    assert checkout_return_url("https://a/pay/complete?attempt=x", "success") == "https://a/pay/complete?attempt=x&checkout=success"
    assert checkout_return_url("https://a/member", "cancelled") == "https://a/member?checkout=cancelled"


@override_settings(SECRET_KEY="another-secret-key-for-this-test-0123456789-0123456789")
def test_the_id_cannot_be_made_without_the_secret():
    assert checkout_attempt(41) != _under_default_key()


def _under_default_key():
    with override_settings(SECRET_KEY="throwaway-local-test-value-0123456789-0123456789-0123456789"):
        return checkout_attempt(41)
