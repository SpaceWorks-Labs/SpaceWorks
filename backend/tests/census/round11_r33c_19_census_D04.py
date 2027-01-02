"""Round 33 lane C, shard 19 (decisions 627, 760, 1016): closing a hosted checkout when staff settle a charge another way.

* ``reconciliation_rail._expire_checkout_best_effort``  the closure is stamped on the charge with the call instant (``stripe_checkout_session_expired_at = now``), once: a Razorpay order
  of a native payment intent is closed locally at the clock the reconciliation ran at and a second call never moves the stamp; a charge with no provider order leaves nothing to stamp.
  The stamp is the only time use (the caller saves the row); the charge is an unsaved ``Payment`` carrying exactly the fields the function reads, so no provider is contacted.
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def expire(invoke, case, patch):
    from apps.payments.models import Payment
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        payment = Payment(provider=Payment.Provider.RAZORPAY, online_rail=Payment.OnlineRail.NATIVE_PAYMENT_INTENT, external_order_id="order_" + case.name)
        freeze(patch, at)
        assert invoke(payment) is True, (case.name, at)
        assert payment.stripe_checkout_session_expired_at == at, (case.name, at, payment.stripe_checkout_session_expired_at)
        freeze(patch, at + timedelta(hours=1))
        assert invoke(payment) is True and payment.stripe_checkout_session_expired_at == at, (case.name, at, "the stamp is set once")
    bare = Payment(provider=Payment.Provider.RAZORPAY, online_rail=Payment.OnlineRail.NATIVE_PAYMENT_INTENT, external_order_id="")
    freeze(patch, end)
    assert invoke(bare) is True and bare.stripe_checkout_session_expired_at is None, (case.name, "no order, nothing to close")


_X = key("payments.reconciliation_rail", "_expire_checkout_best_effort")
CASES = {_X: callable_case(_X, expire)}
