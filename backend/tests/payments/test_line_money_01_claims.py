from django.utils import timezone
import pytest
from rest_framework.exceptions import NotFound

from apps.payments import offline_claims
from apps.payments.models import PaymentClaim, SettlementConfirmation
from apps.payments.pay_links import create_link
from tests.l5_local.helpers import accountless, dues, setup

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("decide", [offline_claims.confirm_claim, offline_claims.reject_claim])
def test_claim_decisions_conceal_out_of_unit_rows_with_maker_checker_enabled(monkeypatch, decide):
    space, manager, payer = setup("line-money-claim-scope", "billing.maker_checker")
    payment = dues(space, payer)
    claim = offline_claims.submit_claim(payment, claimant=payer, reference="BANK-1234", paid_on=timezone.localdate())
    monkeypatch.setattr("apps.payments.unit_payer_scope.payer_user_ids", lambda *args: set())

    with pytest.raises(NotFound) as scoped:
        decide(actor=manager, makerspace_id=space.pk, claim_id=claim.pk)
    with pytest.raises(NotFound) as missing:
        decide(actor=manager, makerspace_id=space.pk, claim_id=0)

    assert (scoped.value.status_code, scoped.value.get_codes()) == (404, "not_found")
    assert scoped.value.detail == missing.value.detail
    claim.refresh_from_db()
    assert claim.status == PaymentClaim.Status.SUBMITTED
    assert not SettlementConfirmation.objects.filter(payment=payment).exists()


def test_claim_rejects_a_link_revoked_after_resolution():
    space, manager, _ = setup("line-money-link-revoked")
    payment = accountless(space, manager)
    old, _ = create_link(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)
    create_link(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)

    with pytest.raises(NotFound) as refused:
        offline_claims.submit_claim(payment, claimant=None, reference="BANK-1234", paid_on=timezone.localdate(),
                                    pay_link=old)

    assert (refused.value.status_code, str(refused.value.detail["code"])) == (404, "pay_link_invalid")
    assert not PaymentClaim.objects.filter(payment=payment).exists()
