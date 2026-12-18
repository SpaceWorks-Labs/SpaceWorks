"""Decision 623: the staff member who proposed an offline settlement is never told about it; every confirmer is."""

import pytest

from apps.payments.maker_checker import ConfirmationConflict
from apps.payments.models import SettlementConfirmation
from apps.payments.reconciliation import mark_offline
from tests.l5_local.helpers import dues, setup
from tests.payments.notice_proofs_d15_pay_helpers import (  # noqa: F401
    LEDGER_SOURCE, envelopes, inline_notices, second_staff, staff_rows,
)
from tests.return_helpers import settlement_details

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def test_the_proposer_is_skipped_whoever_proposes_and_a_refused_or_replayed_proposal_adds_none(
        django_capture_on_commit_callbacks):
    space, manager, payer = setup("n623-maker", "billing.maker_checker")
    second = second_staff(space, "n623-maker")
    payment = dues(space, payer)
    with django_capture_on_commit_callbacks(execute=True):
        mark_offline(payment, second, settlement_details(reference="CASH-1"))  # the second staff member is the maker
    proposal = SettlementConfirmation.objects.get(payment=payment)
    assert proposal.proposed_by_id == second.pk
    expected = staff_rows(LEDGER_SOURCE, proposal, manager)
    assert envelopes(space, "settlement_awaiting_confirmation") == expected
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(ConfirmationConflict) as refused:
        mark_offline(payment, manager, settlement_details(reference="CASH-2"))
    assert refused.value.detail["code"] == "settlement_awaiting_confirmation"
    assert envelopes(space, "settlement_awaiting_confirmation") == expected
