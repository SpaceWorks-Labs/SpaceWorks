"""persona-fx-lending F8: the self-checkout result names the due time and the space's zone."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.hardware_requests.models import PublicToolLoan
from apps.hardware_requests.self_checkout_serializers import PublicToolLoanSerializer
from tests.return_helpers import make_issued_request, make_member, make_product, make_space

pytestmark = pytest.mark.django_db


def test_result_carries_due_at_and_time_zone():
    space = make_space("selfcheck-due")
    space.timezone = "Europe/Berlin"
    space.save(update_fields=["timezone"])
    request = make_issued_request(space, make_member("selfcheck-due-manager", space), [(make_product(space), 1)])
    due = timezone.now() + timedelta(days=7)
    loan = PublicToolLoan.objects.create(makerspace=space, request=request, requester=request.requester,
                                         target_type="product", target_id=1, target_label="Drill", due_at=due)
    data = PublicToolLoanSerializer(loan).data
    assert data["status"] == "checked_out"
    assert data["due_at"] is not None
    assert data["time_zone"] == "Europe/Berlin"
