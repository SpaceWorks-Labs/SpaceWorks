"""A link whose answer was lost is found again: one charge never has two payable links, nor a 503 for good. No database.

The stand-in answers in the shapes of razorpay.com/docs/api/payments/payment-links (create, fetch all, cancel)."""
import io
import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from apps.payments.providers import razorpay
from apps.payments.providers.base import CheckoutRequest, PaymentsUnavailable
from apps.payments.resolution import PaymentSource

SOURCE = PaymentSource("raw", "secret", "whsec", publishable_key="key")
REQUEST = CheckoutRequest(
    amount_minor=1250, currency="inr", description="Loan", reference="42", success_url="https://a.test/ok",
    cancel_url="https://a.test/no", metadata={"payment_id": 42, "makerspace_id": 7}, idempotency_key="payment-checkout-42-0")


class Razorpay:
    """Keeps links like the real service; `lose` makes the link and then cuts the answer off."""

    def __init__(self):
        self.links, self.lose, self.hidden, self.cancel_refused = [], False, False, False

    def refuse(self, url, text):
        body = {"error": {"code": "BAD_REQUEST_ERROR", "description": text, "source": "NA", "step": "NA",
                          "reason": "NA", "metadata": {}}}
        raise urllib.error.HTTPError(url, 400, "Bad Request", {}, io.BytesIO(json.dumps(body).encode()))

    def add(self, **fields):
        number = len(self.links) + 1
        self.links.append({"accept_partial": False, "amount_paid": 0, "cancelled_at": 0, "expired_at": 0,
                           "id": f"plink_{number}", "payments": [], "short_url": f"https://rzp.io/i/{number}",
                           "status": "created", "user_id": "", **fields})
        return self.links[-1]

    def __call__(self, request, *, timeout):
        parts = urlsplit(request.full_url)
        if request.method == "GET":
            wanted = parse_qs(parts.query).get("reference_id")
            if wanted:
                found = [] if self.hidden else [x for x in self.links if x["reference_id"] == wanted[0]]
                return io.BytesIO(json.dumps({"payment_links": found}).encode())
            return io.BytesIO(json.dumps(next(x for x in self.links if parts.path.endswith(x["id"]))).encode())
        if parts.path.endswith("/cancel"):
            if self.cancel_refused:
                self.refuse(request.full_url, "Payment link cannot be cancelled.")
            link = next(x for x in self.links if x["id"] in parts.path)
            link["status"] = "cancelled"
            return io.BytesIO(json.dumps(link).encode())
        body = json.loads(request.data)
        if any(x["reference_id"] == body["reference_id"] for x in self.links):
            self.refuse(request.full_url, "payment link creation with reference ID already attempted")
        link = self.add(**{key: body[key] for key in ("amount", "currency", "reference_id", "notes")})
        if self.lose:
            raise TimeoutError
        return io.BytesIO(json.dumps(link).encode())

    @property
    def payable(self):
        return [link["id"] for link in self.links if link["status"] == "created"]


@pytest.fixture
def service(monkeypatch):
    service = Razorpay()
    monkeypatch.setattr(razorpay.urllib.request, "urlopen", service)
    return service


def _open():
    return razorpay.RazorpayProvider().create_checkout(SOURCE, REQUEST)


def _left_behind(service, **changes):
    return service.add(**{"amount": 1250, "currency": "INR", "reference_id": "42",
                          "notes": {"payment_id": "42", "makerspace_id": "7"}, **changes})


def test_a_link_whose_answer_was_lost_is_used_at_the_next_try(service):
    service.lose = True
    with pytest.raises(PaymentsUnavailable):
        _open()
    service.lose = False
    assert (_open().order_id, _open().checkout_url) == ("plink_1", "https://rzp.io/i/1")
    assert len(service.links) == 1


@pytest.mark.parametrize("changes", [{"amount": 900}, {"currency": "USD"}, {"accept_partial": True}])
def test_a_link_that_does_not_fit_is_cancelled_before_another_is_made(service, changes):
    _left_behind(service, **changes)
    assert _open().order_id == "plink_2"
    assert service.payable == ["plink_2"] and service.links[1]["reference_id"] == "42-r2"


def test_no_second_link_while_the_first_cannot_be_closed(service):
    _left_behind(service, amount=900)
    service.cancel_refused = True
    with pytest.raises(PaymentsUnavailable):
        _open()
    assert service.payable == ["plink_1"]


@pytest.mark.parametrize("status", ["cancelled", "expired"])
def test_a_closed_link_is_followed_by_one_new_one_even_if_that_answer_is_lost_too(service, status):
    _left_behind(service, status=status)
    service.lose = True
    with pytest.raises(PaymentsUnavailable):
        _open()
    service.lose = False
    assert _open().order_id == "plink_2" and service.payable == ["plink_2"]


def test_a_paid_link_is_returned_so_that_its_money_is_found(service):
    _left_behind(service, status="paid", amount_paid=1250)
    assert _open().order_id == "plink_1" and len(service.links) == 1


@pytest.mark.parametrize("notes", [[], {"payment_id": "42", "makerspace_id": "8"}, {"payment_id": "41", "makerspace_id": "7"}])
def test_a_link_of_something_else_is_neither_used_nor_cancelled(service, notes):
    _left_behind(service, notes=notes)
    assert _open().order_id == "plink_2" and service.payable == ["plink_1", "plink_2"]


def test_a_link_that_razorpay_does_not_show_yet_makes_no_second_one(service):
    _left_behind(service)
    service.hidden = True
    with pytest.raises(PaymentsUnavailable):
        _open()
    assert len(service.links) == 1


def test_another_refusal_about_the_reference_is_not_taken_for_a_duplicate():
    error = razorpay.RazorpayRequestError(400, "BAD_REQUEST_ERROR", "reference_id: the length must be no more than 40.")
    assert error.is_duplicate_reference is False
