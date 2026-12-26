"""Stripe is asked about old pages before the key change takes a lock (database-free)."""
from types import SimpleNamespace

import pytest

from apps.payments import closed_sessions
from apps.payments.credential_validation import changed_credentials

STORED = SimpleNamespace(pk=1, get_stripe_secret_key=lambda: "old", get_stripe_webhook_secret=lambda: "hook")


class _Open(list):
    def filter(self, **wanted):
        return _Open(row for row in self if all(getattr(row, key) == value for key, value in wanted.items()))

    def order_by(self, field):
        return self

    def exists(self):
        return bool(self)


@pytest.fixture
def stripe(monkeypatch):
    pages, asked, stored = _Open(), [], []
    answers = {}
    monkeypatch.setattr(closed_sessions, "open_sessions", lambda provider, makerspace_id=None: pages)
    monkeypatch.setattr("apps.payments.resolution.source_for_payment", lambda payment: "source")
    monkeypatch.setattr(closed_sessions.stripe_client, "checkout_session_is_closed",
                        lambda source, session: asked.append(session) or answers.get(session, True))
    monkeypatch.setattr(closed_sessions, "_store_closed", lambda payment: stored.append(payment.pk))
    return SimpleNamespace(pages=pages, asked=asked, stored=stored, answers=answers)


def _page(pk, status="waived"):
    return SimpleNamespace(pk=pk, status=status, stripe_checkout_session_id=f"cs_{pk}")


def test_an_unchanged_key_asks_nothing(stripe):
    stripe.pages.append(_page(1))
    closed_sessions.release("raw", STORED, {"stripe_secret_key": "old", "default_currency": "inr"}, 4)
    assert stripe.asked == []


def test_closed_pages_are_stored_until_one_may_still_be_open(stripe):
    stripe.pages += [_page(1), _page(2), _page(3)]
    stripe.answers["cs_2"] = False
    closed_sessions.release("raw", STORED, {"stripe_secret_key": "new"}, 4)
    assert (stripe.asked, stripe.stored) == (["cs_1", "cs_2"], [1])


def test_one_request_asks_about_a_bounded_number_of_pages(stripe):
    stripe.pages += [_page(pk) for pk in range(50)]
    closed_sessions.release("connect", STORED, {"stripe_secret_key": "new"})
    assert len(stripe.asked) == closed_sessions.PAGES_PER_REQUEST


def test_a_pending_charge_of_the_space_is_refused_without_a_call(stripe):
    stripe.pages += [_page(1), _page(2, status="pending")]
    closed_sessions.release("raw", STORED, {"stripe_secret_key": "new"}, 4)
    assert stripe.asked == []


def test_an_unreadable_secret_counts_as_changed():
    def broken():
        raise ValueError("wrong key")

    assert changed_credentials(SimpleNamespace(get_stripe_secret_key=broken), {"stripe_secret_key": ""}) == [
        "stripe_secret_key"]
