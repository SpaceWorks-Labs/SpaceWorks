"""D15 (decision 620): the desk's manual payment reminder (242(b)) is the catalogue event `manual_reminder`."""
import pytest

from apps.payments.area_reminder import send_reminder
from apps.payments.models import Payment
from apps.payments.pay_links import PayLinkRefused
from tests.l5_local.helpers import dues, setup
from tests.payments.notice_proofs_d15_pay_helpers import (  # noqa: F401
    envelopes, inline_notices, member_rows,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def test_manual_reminder_reaches_only_the_payer_once_per_day_and_a_settled_charge_none():
    space, manager, payer = setup("d15-manual-reminder")
    payment = dues(space, payer)
    assert envelopes(space, "manual_reminder") == []
    send_reminder(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)
    assert envelopes(space, "manual_reminder") == member_rows("payments.ledger", payment, payer)
    # The same local day repeats the same revision: still exactly one notice.
    send_reminder(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)
    assert envelopes(space, "manual_reminder") == member_rows("payments.ledger", payment, payer)
    # A settled charge cannot be reminded: typed refusal and nothing new is queued.
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_OFFLINE)
    with pytest.raises(PayLinkRefused):
        send_reminder(actor=manager, makerspace_id=space.pk, payment_id=payment.pk)
    assert envelopes(space, "manual_reminder") == member_rows("payments.ledger", payment, payer)
