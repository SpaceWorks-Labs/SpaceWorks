"""A kiosk knows before it goes offline that the issue would be refused (screens-09-r3 F4)."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.hardware_requests import handover_workflow, issue_blocks
from apps.hardware_requests.loan_eligibility import OverdueLoanBlock
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.payments.models import MakerspacePaymentSettings, Payment
from apps.presence.guard import PresenceRequired, WaiverAcceptanceRequired


def _raise(error):
    def refuse(*_, **__):
        raise error
    return refuse


def test_each_refusal_of_the_issue_is_named_in_the_workflows_order(monkeypatch):
    borrower = SimpleNamespace(pk=7, is_active=True, access_status="active", deletion_requested_at=None,
                               AccessStatus=SimpleNamespace(ACTIVE="active"))
    request = SimpleNamespace(status="accepted", requester=borrower, makerspace=SimpleNamespace(anonymous_requester_id=9),
                              anonymous_idempotency_key_fingerprint="", anonymous_payload_fingerprint="")
    state = {"blocking": False, "unpaid": True, "borrow": "full"}
    monkeypatch.setattr(issue_blocks, "blocking_deposit_unpaid", lambda _: state["blocking"])
    monkeypatch.setattr(issue_blocks, "deposit_unpaid", lambda _: state["unpaid"])
    monkeypatch.setattr(issue_blocks, "require_no_overdue_block", lambda *_, **__: None)
    monkeypatch.setattr(issue_blocks.availability, "enforce_request_borrow_limits", lambda *_, **__: None)
    lending = issue_blocks.guest_lending
    monkeypatch.setattr(lending, "guest_issue_pass", lambda _: object())
    monkeypatch.setattr(lending, "require_deposit_possible", lambda *_: None)
    monkeypatch.setattr(lending, "pass_entitlements", lambda _: SimpleNamespace(borrow=state["borrow"]))
    monkeypatch.setattr(lending, "require_checked_in", lambda _: None)
    monkeypatch.setattr(issue_blocks, "require_issue_demands", lambda _: None)
    reason = issue_blocks.issue_blocked_reason

    assert reason(request) == ""
    monkeypatch.setattr(issue_blocks.availability, "enforce_request_borrow_limits", _raise(ValidationError({"code": "loan_limit"})))
    assert reason(request) == "borrow_limit"
    monkeypatch.setattr(issue_blocks, "require_no_overdue_block", _raise(OverdueLoanBlock()))
    assert reason(request) == "overdue"
    for field, stopped, fine in (("access_status", "restricted", "active"), ("access_status", "suspended", "active"),
                                 ("is_active", False, True), ("deletion_requested_at", timezone.now(), None)):
        setattr(borrower, field, stopped)
        assert reason(request) == "borrower_blocked", field
        setattr(borrower, field, fine)
    borrower.is_active, request.makerspace.anonymous_requester_id = False, borrower.pk
    assert reason(request) == "overdue"  # the shared contact account is inactive on purpose
    borrower.is_active = True
    state["borrow"] = "full_with_deposit"
    assert reason(request) == "deposit_due"
    state["unpaid"] = False
    assert reason(request) == "overdue"
    monkeypatch.setattr(lending, "require_checked_in", _raise(PresenceRequired()))
    assert reason(request) == "not_checked_in"
    refusal = WaiverAcceptanceRequired()
    refusal.block_reason = "waiver_missing"
    monkeypatch.setattr(issue_blocks, "require_issue_demands", _raise(refusal))
    assert reason(request) == "waiver_missing"
    monkeypatch.setattr(issue_blocks, "require_issue_demands", lambda _: None)
    monkeypatch.setattr(lending, "guest_issue_pass", _raise(GuestPassError("guest_pass_required", "x", status_code=403)))
    assert reason(request) == "guest_pass"
    state["blocking"] = True
    assert reason(request) == "deposit_due"
    request.status = "issued"
    assert reason(request) == ""


def test_the_issue_runs_every_gate_the_kiosk_asks_in_the_same_order(monkeypatch):
    """The issue is run up to its last gate; a gate left out of either side, or in another order, fails here (r4 F1)."""
    ran, stop = [], RuntimeError("the last gate")
    last = issue_blocks.ISSUE_BLOCKS[-1]

    def gate(reason):
        def run(_request, actor, _lines):
            ran.append((reason, actor))
            if actor is not None and reason == last:
                raise stop
        return run

    monkeypatch.setattr(issue_blocks, "_GATES", {reason: gate(reason) for reason in issue_blocks._GATES})
    assert set(issue_blocks.ISSUE_BLOCKS) == set(issue_blocks._GATES)
    request = SimpleNamespace(pk=1, status="accepted", makerspace_id=1, makerspace=object())
    for name in ("EvidencePhoto", "storage", "transaction", "lock_makerspace", "lock_issue_box", "charge_storage_once",
                 "mark_consumed", "lock_evidence_for_attachment"):
        monkeypatch.setattr(handover_workflow, name, MagicMock())
    monkeypatch.setattr(handover_workflow.storage, "EvidenceObjectValidationError", ValueError)
    handover_workflow.transaction.atomic.return_value.__exit__.return_value = False
    monkeypatch.setattr(handover_workflow, "locked_request", lambda _: request)
    monkeypatch.setattr(handover_workflow, "prepare_issue", lambda *_: ([{"issued": 1, "released": 0}], [], "", []))
    with pytest.raises(RuntimeError, match="the last gate"):
        handover_workflow.issue_request("operator", request, 4)
    issued = [reason for reason, actor in ran if actor == "operator"]
    ran.clear()
    assert issue_blocks.issue_blocked_reason(request) == ""
    assert tuple(dict.fromkeys(issued)) == tuple(reason for reason, _ in ran) == issue_blocks.ISSUE_BLOCKS


@pytest.fixture
def desk(settings):
    from cryptography.fernet import Fernet
    from tests.hardware_requests.test_kiosk_online import ORIGIN, kiosk_space, leased, make_staff
    from tests.return_helpers import check_in_borrower, make_accepted_request, make_product

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "test-only-independent-station-pepper"
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    space = kiosk_space("kiosk-issue-blocks")
    client, token, headers, _ = leased(space, make_staff(space))
    request = make_accepted_request(space, make_product(space, name="Drill"), 1)
    check_in_borrower(space, request.requester)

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


@pytest.mark.django_db
def test_the_package_names_a_restricted_borrower(desk):
    _space, request, reason = desk
    borrower = request.requester
    assert reason() == ""
    borrower.access_status = borrower.AccessStatus.RESTRICTED
    borrower.save(update_fields=["access_status"])
    assert reason() == "borrower_blocked"


@pytest.mark.django_db
def test_the_package_names_a_full_borrow_limit(desk):
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy

    space, request, reason = desk
    space.enabled_features = [*space.enabled_features, "loans.limits"]
    space.save(update_fields=["enabled_features"])
    MakerspaceLoanPolicy.objects.update_or_create(makerspace=space, defaults={"loan_max_active": 1, "loan_max_items": 0})
    assert reason() == ""
    HardwareRequest.objects.create(
        makerspace=space, requester=request.requester, requester_username=request.requester_username,
        status=HardwareRequest.Status.ISSUED, requested_for="x")
    assert reason() == "borrow_limit"
