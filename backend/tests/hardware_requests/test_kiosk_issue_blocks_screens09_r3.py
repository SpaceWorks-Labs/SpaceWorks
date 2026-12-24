"""A kiosk knows before it goes offline that the issue would be refused (screens-09-r3 F4)."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.hardware_requests import issue_blocks
from apps.hardware_requests.loan_eligibility import OverdueLoanBlock
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.payments.models import MakerspacePaymentSettings, Payment


def _raise(error):
    def refuse(*_, **__):
        raise error
    return refuse


def test_each_refusal_of_the_issue_is_named_in_the_workflows_order(monkeypatch):
    request = SimpleNamespace(status="accepted", requester=object(), makerspace=object(),
                              anonymous_idempotency_key_fingerprint="", anonymous_payload_fingerprint="")
    state = {"blocking": False, "unpaid": True, "borrow": "full"}
    monkeypatch.setattr(issue_blocks, "blocking_deposit_unpaid", lambda _: state["blocking"])
    monkeypatch.setattr(issue_blocks, "deposit_unpaid", lambda _: state["unpaid"])
    monkeypatch.setattr(issue_blocks, "require_no_overdue_block", lambda *_, **__: None)
    lending = issue_blocks.guest_lending
    monkeypatch.setattr(lending, "guest_issue_pass", lambda _: object())
    monkeypatch.setattr(lending, "require_deposit_possible", lambda *_: None)
    monkeypatch.setattr(lending, "pass_entitlements", lambda _: SimpleNamespace(borrow=state["borrow"]))
    reason = issue_blocks.issue_blocked_reason

    assert reason(request) == ""
    monkeypatch.setattr(issue_blocks, "require_no_overdue_block", _raise(OverdueLoanBlock()))
    assert reason(request) == "overdue"
    state["borrow"] = "full_with_deposit"
    assert reason(request) == "deposit_due"
    state["unpaid"] = False
    assert reason(request) == "overdue"
    monkeypatch.setattr(lending, "guest_issue_pass", _raise(GuestPassError("guest_pass_required", "x", status_code=403)))
    assert reason(request) == "guest_pass"
    state["blocking"] = True
    assert reason(request) == "deposit_due"
    request.status = "issued"
    assert reason(request) == ""


@pytest.fixture
def desk(settings):
    from cryptography.fernet import Fernet
    from tests.hardware_requests.test_kiosk_online import ORIGIN, kiosk_space, leased, make_staff
    from tests.return_helpers import make_accepted_request, make_product

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "test-only-independent-station-pepper"
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    space = kiosk_space("kiosk-issue-blocks")
    client, token, headers, _ = leased(space, make_staff(space))
    request = make_accepted_request(space, make_product(space, name="Drill"), 1)

    def reason():
        response = client.post(reverse("kiosk-station-work-package", kwargs={"public_token": token}),
                               {"kind": "reviewed_request", "id": request.pk}, format="json", **headers)
        assert response.status_code == 200, response.data
        return response.data["issue_blocked_reason"]

    return space, request, reason


@pytest.mark.django_db
def test_the_package_names_an_unpaid_blocking_deposit_without_raising_it(desk):
    space, _request, reason = desk
    assert reason() == ""
    space.enabled_features = [*space.enabled_features, "charges.enabled", "charges.loans"]
    space.save(update_fields=["enabled_features"])
    row = MakerspacePaymentSettings.for_makerspace(space)
    row.loan_deposit_mode = MakerspacePaymentSettings.LoanDepositMode.FIXED
    row.loan_deposit_amount, row.loan_deposit_blocks_issue = Decimal("5.00"), True
    row.save()
    from apps.hardware_requests.loan_charges_common import loans_enabled
    assert loans_enabled(space)
    assert reason() == "deposit_due"
    assert not Payment.objects.filter(makerspace=space).exists()


@pytest.mark.django_db
def test_the_package_names_an_overdue_borrower(desk):
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy

    space, request, reason = desk
    MakerspaceLoanPolicy.objects.update_or_create(makerspace=space, defaults={"block_new_loans_after_overdue_days": 1})
    HardwareRequest.objects.create(
        makerspace=space, requester=request.requester, requester_username=request.requester_username,
        status=HardwareRequest.Status.ISSUED, requested_for="x", return_due_at=timezone.now() - timedelta(days=3))
    assert reason() == "overdue"
