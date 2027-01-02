"""SECURITY-REVIEW-JOIN F-2: decision 977 'Who can use loans' is not asked on the public self-checkout route.

`RequestSubmitView` calls `eligibility.require(..., "loan", ...)`; `PublicToolCheckoutView` (member issues a QR tool to
themselves) never does, so a member a manager excluded from loans can still take a tool. A `loan` rule the caller
cannot satisfy must refuse the checkout with 403 `eligibility_refused` (test FAILS: the checkout returns 201).
"""
import pytest
from django.urls import reverse

from apps.boxes.models import QrCode
from apps.groupings.models_eligibility import EligibilityPolicy
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.operations.route_support_cx11b_g4 import send

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending, pytest.mark.area_inventory]


def test_loan_rule_applies_to_self_checkout(monkeypatch):
    space, client, _actor, product, issue, _returned = handout_world(False, monkeypatch)
    EligibilityPolicy.objects.create(makerspace=space, area="loan", item_key="", rule={"audience": "invite"})
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    url = reverse("hardware_requests:public-tool-checkout", kwargs={"makerspace_slug": space.slug})
    response = send(client, "POST", url, {"payload": qr.payload, "evidence_id": issue.pk, "remark": "ok"})
    assert response.status_code == 403, response.status_code
    assert response.data.get("code") == "eligibility_refused" or response.data.get("reason_code")
