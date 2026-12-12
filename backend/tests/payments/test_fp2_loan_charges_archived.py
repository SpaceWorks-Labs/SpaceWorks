import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.payments.models import LoanFeeWaiver, Payment, RefundCase
from tests.modules.switch_matrix_helpers import root_client
from tests.payments.pricing.test_loan_fee_waivers import charge, client, loan, url  # noqa: F401
from tests.payments.test_archived_space_payments import _archive

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("platform", [False, True], ids=["staff", "superadmin"])
def test_archived_loan_hides_charges_and_waivers(loan, platform):  # noqa: F811
    space, staff, request = loan
    rental = charge(space, request, Payment.SubjectType.LOAN_RENTAL, "6.00")
    caller = root_client(verified=True) if platform else client(staff)
    _archive(space)
    audits = AuditLog.objects.count()
    payments = Payment.objects.count()
    cases = RefundCase.objects.count()

    responses = (
        caller.get(reverse("loan-charges", args=[space.pk, request.pk])),
        caller.get(url(space, request)),
        caller.post(url(space, request), {"reason": "Goodwill"}, format="json"),
    )
    for response in responses:
        assert (response.status_code, response.json()["code"]) == (404, "not_found")

    rental.refresh_from_db()
    assert rental.status == Payment.Status.PENDING
    assert not LoanFeeWaiver.objects.filter(request=request).exists()
    assert (AuditLog.objects.count(), Payment.objects.count(), RefundCase.objects.count()) == (audits, payments, cases)
