"""D15 (decision 626): a venue fee raised on publish reaches its payer as the ledger's `charge_raised` notice, once."""
import pytest
from django.db import transaction

from apps.events import services, venue_fees
from apps.events.models import EventVenueFee
from apps.events.orders_errors import OrderRefused
from apps.payments.models import Payment
from tests.events.orders_helpers import l6_space, make_staff, verified
from tests.events.test_venue_fees import _draft, _put
from tests.payments.notice_proofs_d15_pay_helpers import envelopes, inline_notices, member_rows, staff_rows  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]


def test_the_venue_fee_charge_tells_the_payer_once_and_a_second_charge_none(django_capture_on_commit_callbacks):
    space = l6_space("d15-venue-fee")
    staff, organiser = make_staff(space), verified("d15-organiser")
    event = _draft(space, payer=organiser)
    configured = _put(staff, event, {"payer_id": organiser.pk, "mode": "custom", "basis": "flat", "amount": "50.00"})
    assert configured.status_code == 200, configured.data
    assert envelopes(space, "charge_raised") == []
    with django_capture_on_commit_callbacks(execute=True):
        services.publish(event, actor=staff)
    fee = EventVenueFee.objects.get()
    payment = Payment.objects.get(subject_type="event_venue_fee", subject_id=fee.pk)
    # Ledger fan-out: the payer's own notice plus the space manager's staff summary of the new debt
    # (`charge_raised` is not in payments.notifications_p2.OWNER_ONLY, decision 620; a payer-only run is `requester_only`).
    expected = sorted(member_rows("payments.ledger", payment, organiser) + staff_rows("payments.ledger", payment, staff))
    assert envelopes(space, "charge_raised") == expected
    assert [r for r in envelopes(space, "charge_raised") if r[1] == "requester"] == member_rows("payments.ledger", payment, organiser)
    with pytest.raises(OrderRefused) as refused, transaction.atomic():  # already charged: nothing is raised or sent again
        venue_fees.charge(event, actor=staff)
    assert refused.value.code == "venue_fee_charged"
    assert envelopes(space, "charge_raised") == expected
