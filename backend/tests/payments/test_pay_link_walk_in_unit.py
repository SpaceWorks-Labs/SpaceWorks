"""persona-fx-borrowers F6 without a database: who counts as a payer without an account."""

from apps.payments.pay_links import payer_has_no_account


def test_no_member_or_a_walk_in_member_pays_by_link_and_an_account_does_not():
    assert payer_has_no_account(None, set())
    assert payer_has_no_account(5, {5})
    assert not payer_has_no_account(6, {5})
