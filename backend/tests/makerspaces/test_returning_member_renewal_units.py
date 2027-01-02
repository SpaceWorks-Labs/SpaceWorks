"""A renewal's money opens the next term or goes back, never both. No database."""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from apps.makerspaces import membership_plan_services, membership_plan_types, membership_renewal_conditions
from apps.makerspaces import membership_renewal_notifications, membership_renewals
from apps.makerspaces.models import MembershipTerm
from apps.payments.models import Payment


@pytest.mark.parametrize("goes_back", [True, False])
def test_the_worker_asks_again_under_the_payment_lock(monkeypatch, goes_back):
    """The list was read before the lock, so the answer can have changed since."""
    asked, opened = [], Mock(return_value=NS(pk=9))

    def rows(_space=None):
        def look(*conditions, **_named):
            if conditions:
                asked.append("asked")
                return NS(exists=lambda: goes_back)
            return NS(exists=lambda: False)
        return NS(filter=look)

    locked = Mock()
    locked.select_for_update.return_value.get.side_effect = lambda **_where: asked.append("locked")
    monkeypatch.setattr(Payment, "objects", locked)
    monkeypatch.setattr(membership_renewals, "renewal_terms", rows)
    monkeypatch.setattr(membership_renewals.audit, "record", Mock())
    monkeypatch.setattr(membership_renewal_notifications, "notify_term", Mock())
    monkeypatch.setattr(membership_plan_services, "create_term", opened)
    monkeypatch.setattr(membership_plan_types, "late_renewal_start", lambda *_a: None)
    plan = NS(pk=3, renews=True)
    for name, answer in (("renewal_group_eligible", True), ("hold_reason", None), ("target_plan", plan)):
        monkeypatch.setattr(membership_renewal_conditions, name, lambda *_a, answer=answer: answer)
    term = NS(pk=5, plan=plan, plan_id=3, ends_at=None, membership_id=2, renewal_payment_id=7, renewal_covered_at=None,
              renewal_payment=NS(status="paid_online", amount=20), membership=NS(makerspace_id=1, makerspace=NS(pk=1)))

    assert membership_renewals._open_next(term) is not goes_back
    assert opened.called is not goes_back
    assert asked == ["locked", "asked"]


def test_the_list_leaves_out_money_that_arrived_for_a_cancelled_renewal():
    sql = str(MembershipTerm.objects.filter(membership_renewals.owed_back()).query)
    assert '"payments_paymentcaptureflag"' in sql
    flags = sql[sql.index('"payments_paymentcaptureflag"'):]
    assert all(part in flags for part in ("late", "canceled", "declined", "issue_received"))
    assert "duplicate" not in flags  # a second payment is about other money
