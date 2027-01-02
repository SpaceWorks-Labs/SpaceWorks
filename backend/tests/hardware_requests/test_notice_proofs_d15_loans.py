"""D15 notice proofs for loan money: `rental_raised` (the loan-specific staff notice) and `fees_waived`.

Both are staff-only domain summaries written by `hardware_requests.notifications_p2_requests`. The generic
owner notice for the same charge is `charge_raised` (the payments ledger), a different key proved elsewhere,
so every assertion here filters on the exact event. Real seams: `workflow.issue_request` (raising the rental
post-commit) and `waivers.waive_loan`.
"""
import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.integrations.models_contract import NotificationEnvelope
from apps.payments.models import LoanFeeWaiver, Payment, PricingDefault
from apps.payments.pricing.errors import WaiverExists, WaiverReasonRequired
from apps.payments.pricing.waivers import waive_loan
from tests.hardware_requests.test_loan_payments import (  # noqa: F401 -- autouse fixture
    accepted_loan, issue, loan_payment, quiet_storage_and_stripe,
)
from tests.hardware_requests.test_loan_rental import space_with_rental
from tests.payments.pricing.helpers import member, pricing_space
from tests.return_helpers import make_member, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def _rows(space, event):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event)


def test_rental_raised_reaches_exactly_the_loan_staff_once_and_a_free_or_replayed_rental_adds_none(
        django_capture_on_commit_callbacks):
    from apps.hardware_requests.loan_charges_rental import raise_rental

    space, staff = space_with_rental("d15-rental")
    other_manager = User.objects.get(username="d15-rental-sm")  # the manager `pricing_space` built
    request = accepted_loan(space, staff, product=make_product(space), quantity=1)
    issue(staff, request, django_capture_on_commit_callbacks)
    rental = loan_payment(request, Payment.SubjectType.LOAN_RENTAL)
    rows = _rows(space, "rental_raised")
    assert rows.count() == 2
    assert set(rows.values_list("recipient_id", flat=True)) == {staff.pk, other_manager.pk}
    assert set(rows.values_list("audience", flat=True)) == {"staff"}
    assert set(rows.values_list("source_id", flat=True)) == {str(rental.pk)}
    request.refresh_from_db()
    assert raise_rental(request, staff, at="checkout") is None  # the loan already carries its one rental
    assert _rows(space, "rental_raised").count() == 2
    PricingDefault.objects.filter(makerspace=space, domain="loans").update(mode="free")
    free = accepted_loan(space, staff, product=make_product(space, name="Free"))
    issue(staff, free, django_capture_on_commit_callbacks)
    assert loan_payment(free, Payment.SubjectType.LOAN_RENTAL) is None
    assert _rows(space, "rental_raised").count() == 2


def test_fees_waived_reaches_exactly_the_loan_staff_once_and_a_refused_or_repeated_waiver_adds_none():
    space, manager = pricing_space("d15-waive")
    second = make_member("d15-waive-second", space)
    outsider = member(space, "d15-waive-member")  # a plain member holds no return authority
    request = accepted_loan(space, manager, product=make_product(space))
    with pytest.raises(PermissionDenied):
        waive_loan(request, outsider, reason="not allowed")
    with pytest.raises(WaiverReasonRequired):
        waive_loan(request, manager, reason="  ")
    assert not _rows(space, "fees_waived").exists()
    result = waive_loan(request, manager, reason="Goodwill")
    waiver = result["waiver"]
    rows = _rows(space, "fees_waived")
    assert rows.count() == 2
    assert set(rows.values_list("recipient_id", flat=True)) == {manager.pk, second.pk}
    assert set(rows.values_list("audience", flat=True)) == {"staff"}
    assert set(rows.values_list("source_id", flat=True)) == {str(waiver.pk)}
    assert LoanFeeWaiver.objects.filter(request=request).count() == 1
    with pytest.raises(WaiverExists):
        waive_loan(request, manager, reason="Again")
    assert _rows(space, "fees_waived").count() == 2
