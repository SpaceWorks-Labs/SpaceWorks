"""Decision 977 "Who can use loans", asked by every loan entry point (SECURITY-REVIEW-JOIN F-2).

Request submit, QR self-checkout and the staff direct handout all go through here so no route can lend around the
policy. An account-less contact borrower is judged as an anonymous visitor, exactly as request submit judges one.
"""
from apps.groupings import eligibility

BORROW = {"purpose": "borrow"}


def require_loan_eligible(actor, makerspace, products=()):
    """Refuse (403 `eligibility_refused`) unless `actor` may borrow; per-product overrides apply to `products`."""
    keys = [f"product:{getattr(p, 'pk', p)}" for p in products] or [""]
    for key in keys:
        eligibility.require(actor, makerspace, "loan", key, BORROW)
