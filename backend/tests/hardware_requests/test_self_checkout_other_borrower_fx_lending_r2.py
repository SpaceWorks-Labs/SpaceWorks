"""persona-fx-lending-r2 F7: a member returning a tool someone else self-checked out is told what to do next.

The refusal text (persona-fx-lending F13) had no test. Member A self-checks out a tool; member B posts its return
with a valid return photo: 403 `requester_blocked` naming the desk, and the loan stays with A.
"""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.boxes.models import QrCode
from apps.hardware_requests.models import PublicToolLoan
from apps.hardware_requests.self_checkout_workflow import checkout_tool
from tests.accounts.account_factories import make_membership
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.p3_fixbe_helpers import staff_presence
from tests.return_helpers import authenticated_client, make_return_evidence

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending]


def test_another_member_cannot_return_a_self_checked_out_tool(monkeypatch):
    space, _client, member_a, product, issue, _returned = handout_world(False, monkeypatch)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    loan = checkout_tool(space, member_a, qr.payload, evidence_id=issue.pk)
    member_b = User.objects.create(username="fx-r2-other-member", access_status=User.AccessStatus.ACTIVE)
    make_membership(member_b, space)
    staff_presence(member_b, space)
    response = authenticated_client(member_b).post(
        reverse("hardware_requests:public-tool-return", kwargs={"makerspace_slug": space.slug}),
        {"payload": qr.payload, "evidence_id": make_return_evidence(space, member_b).pk, "remark": "Found it on the bench"},
        format="json")
    assert response.status_code == 403, response.data
    assert response.data["code"] == "requester_blocked"
    assert "Bring it to the desk" in str(response.data["detail"])
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT
    assert loan.requester_id == member_a.pk
