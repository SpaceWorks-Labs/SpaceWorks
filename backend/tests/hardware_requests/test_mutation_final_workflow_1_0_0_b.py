"""Release 1.0.0 mutation pins for submission, acceptance and renewal."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.encryption import write_fence
from apps.hardware_requests import renewal_workflow, request_submission_locked, workflow
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.makerspaces.guards import SurfaceOff
from apps.makerspaces.models import Makerspace
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from apps.managed_hosting import extra_quotas
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.hardware_requests.test_account_self_renewal import account_only
from tests.hardware_requests.test_new_states import space_with, submit
from tests.hardware_requests.test_renewal_mutation_pins_0120 import manager
from tests.return_helpers import make_member, make_product, make_user

pytestmark = pytest.mark.django_db


def request_audit(action, request):
    return AuditLog.objects.filter(action=action, target_type="hardware_requests.hardwarerequest",
                                   target_id=str(request.pk))


def test_submit_calls_the_write_fence_and_monthly_quota_before_delegating():
    space = space_with("mf-submit-guards")
    member = make_user("mf-submit-guards-member", access_status=User.AccessStatus.ACTIVE)
    product = make_product(space)
    submit_locked = request_submission_locked.submit_locked

    def submit_after_preflight(*args, **kwargs):
        # The delegated writer performs its own checks for callers that enter there directly.
        fence.assert_called_once_with(space.pk)
        quota.assert_called_once()
        quota_space, quota_key = quota.call_args.args
        assert type(quota_space) is Makerspace
        assert quota_space.pk == space.pk
        assert quota_key == "hardware_requests_monthly"
        assert quota.call_args.kwargs == {}
        return submit_locked(*args, **kwargs)

    with (
        patch.object(write_fence, "assert_mapped_write_allowed",
                     wraps=write_fence.assert_mapped_write_allowed) as fence,
        patch.object(extra_quotas, "check_extra_quota", wraps=extra_quotas.check_extra_quota) as quota,
        patch.object(request_submission_locked, "submit_locked", side_effect=submit_after_preflight),
    ):
        request = submit(space, member, product)

    assert type(request) is HardwareRequest
    stored = HardwareRequest.objects.get(makerspace=space)
    assert (stored.pk, stored.requester_id, stored.status) == (
        request.pk, member.pk, HardwareRequest.Status.PENDING_APPROVAL,
    )
    assert list(stored.items.values_list("product_id", "requested_quantity")) == [(product.pk, 1)]
    log = request_audit("request.submitted", request).get()
    assert (log.makerspace_id, log.actor_id, log.meta) == (space.pk, member.pk, {"account_less": False})
    assert log.meta["account_less"] is False


def test_submit_quota_refusal_leaves_no_request_or_audit():
    space = space_with("mf-submit-quota")
    member = make_user("mf-submit-quota-member", access_status=User.AccessStatus.ACTIVE)
    product = make_product(space)
    audit_count = AuditLog.objects.count()
    refusal = extra_quotas.ExtraQuotaReached("hardware_requests_monthly", 0)

    with (
        patch.object(extra_quotas, "check_extra_quota", side_effect=refusal) as quota,
        patch.object(request_submission_locked, "submit_locked",
                     wraps=request_submission_locked.submit_locked) as writer,
        pytest.raises(extra_quotas.ExtraQuotaReached) as caught,
    ):
        submit(space, member, product)

    quota.assert_called_once_with(space, "hardware_requests_monthly")
    writer.assert_not_called()
    assert caught.value is refusal
    assert (caught.value.status_code, caught.value.code) == (409, "hardware_requests_monthly_quota_reached")
    assert HardwareRequest.objects.filter(makerspace=space).count() == 0
    assert AuditLog.objects.count() == audit_count


@pytest.fixture
def pending_request():
    space = space_with("mf-accept")
    staff = make_member("mf-accept-sm", space)
    member = make_user("mf-accept-member", access_status=User.AccessStatus.ACTIVE)
    request = submit(space, member, make_product(space), 3)
    first = request.items.get()
    second = HardwareRequestItem.objects.create(
        request=request, product=make_product(space, "Second item"), requested_quantity=2,
    )
    return staff, request, first, second


def assert_pending_unchanged(request, first, second):
    request.refresh_from_db()
    assert (request.status, request.accepted_by_id, request.accepted_at) == (
        HardwareRequest.Status.PENDING_APPROVAL, None, None,
    )
    assert dict(request.items.values_list("pk", "accepted_quantity")) == {first.pk: 0, second.pk: 0}
    assert request_audit("request.accepted", request).count() == 0


def test_accept_empty_map_refuses_zero_total_and_keeps_pending_items(pending_request):
    staff, request, first, second = pending_request

    with pytest.raises(RequestValidationError) as caught:
        workflow.accept_request(staff, request, accepted={})

    assert type(caught.value) is RequestValidationError
    assert str(caught.value) == "Accept at least one unit, or reject the request instead."
    assert_pending_unchanged(request, first, second)


@pytest.mark.parametrize("quantity", [-1, 3], ids=["negative", "above-requested"])
def test_accept_rejects_quantities_outside_requested_range(pending_request, quantity):
    staff, request, first, second = pending_request

    with pytest.raises(RequestValidationError) as caught:
        workflow.accept_request(staff, request, accepted={first.pk: first.requested_quantity, second.pk: quantity})

    assert type(caught.value) is RequestValidationError
    assert str(caught.value) == "Accepted quantity must be between 0 and the requested quantity."
    assert_pending_unchanged(request, first, second)


@pytest.mark.parametrize("explicit_zero", [False, True], ids=["omitted", "zero"])
def test_accept_stores_full_quantity_and_zero_for_declined_item(pending_request, explicit_zero):
    staff, request, first, second = pending_request
    accepted = {first.pk: first.requested_quantity}
    if explicit_zero is True:
        accepted[second.pk] = 0

    result = workflow.accept_request(staff, request, accepted=accepted)

    assert type(result) is HardwareRequest
    assert (result.pk, result.status) == (request.pk, HardwareRequest.Status.ACCEPTED)
    request.refresh_from_db()
    assert (request.status, request.accepted_by_id) == (HardwareRequest.Status.ACCEPTED, staff.pk)
    assert dict(request.items.values_list("pk", "accepted_quantity")) == {first.pk: 3, second.pk: 0}
    log = request_audit("request.accepted", request).get()
    assert (log.makerspace_id, log.actor_id, log.meta) == (
        request.makerspace_id, staff.pk, {
            "accepted": {str(first.pk): 3, str(second.pk): 0},
            "items": [{"item_id": first.pk, "product_id": first.product_id, "accepted": 3},
                      {"item_id": second.pk, "product_id": second.product_id, "accepted": 0}],
            "stock": [{"product_id": first.product_id,
                       "before": {"total_quantity": 10, "available_quantity": 10, "reserved_quantity": 0,
                                  "issued_quantity": 0, "damaged_quantity": 0, "lost_quantity": 0, "needs_fix_quantity": 0},
                       "after": {"total_quantity": 10, "available_quantity": 7, "reserved_quantity": 3,
                                 "issued_quantity": 0, "damaged_quantity": 0, "lost_quantity": 0, "needs_fix_quantity": 0}}],
        },
    )


def test_member_renewal_scope_requires_membership_only_when_module_is_enabled():
    space, owner, membership, _, loan, _, _ = setup_loan("mf-renew-member-scope")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"member_accounts"})
    space.save(update_fields=["enabled_modules"])
    membership.delete()

    assert list(renewal_workflow.scope_member_renewal(owner, space).values_list("pk", flat=True)) == []

    account_only(space)

    assert list(renewal_workflow.scope_member_renewal(owner, space).values_list("pk", flat=True)) == [loan.pk]


def test_check_renewal_applies_the_loan_scope_only_to_the_account_only_owner():
    space, owner, membership, product, loan, policy, _ = setup_loan("mf-renew-owner-scope")
    account_only(space)
    membership.delete()
    other = make_user("mf-renew-outsider", access_status=User.AccessStatus.ACTIVE)
    policy.account_self_renewal = True
    policy.loan_max_renewals = 1
    policy.save(update_fields=["account_self_renewal", "loan_max_renewals"])
    product.max_renewals = 2
    product.save(update_fields=["max_renewals"])
    loan.renewal_count = 1
    loan.save(update_fields=["renewal_count"])
    loan.refresh_from_db()

    # The owner sees the product's higher cap. The outsider's RBAC scope has no products from this space.
    assert renewal_workflow.check_renewal(loan, policy, actor=owner, staff=False) is None
    with pytest.raises(ValidationError) as caught:
        renewal_workflow.check_renewal(loan, policy, actor=other, staff=False)

    assert type(caught.value) is ValidationError
    assert (caught.value.status_code, caught.value.detail) == (400, {
        "code": "renewal_limit", "detail": "This loan has reached its renewal limit.",
    })


def test_renewal_actor_guard_allows_absent_password_flag_and_refuses_true_flag():
    class ActorWithoutPasswordFlag:
        is_authenticated = True
        is_active = True
        access_status = User.AccessStatus.ACTIVE
        is_tenant_dump_stub = False

    class FeatureGateReached(Exception):
        pass

    space, owner, _, _, loan, _, _ = setup_loan("mf-renew-actor")
    owner.must_change_password = True
    owner.save(update_fields=["must_change_password"])
    sentinel = FeatureGateReached()

    with patch.object(renewal_workflow, "require_feature_locked", side_effect=sentinel) as gate:
        with pytest.raises(FeatureGateReached) as passed:
            workflow.renew_loan(ActorWithoutPasswordFlag(), loan)
        with pytest.raises(PermissionDenied) as denied:
            workflow.renew_loan(owner, loan)

    gate.assert_called_once_with(space.pk, "loans.renewals")
    assert passed.value is sentinel
    assert type(denied.value) is PermissionDenied
    assert (denied.value.status_code, denied.value.get_codes(), str(denied.value)) == (
        403, "permission_denied", "An active, unrestricted actor is required to renew a loan.",
    )


def test_renewal_checks_the_request_workflow_module():
    space, owner, _, _, loan, _, _ = setup_loan("mf-renew-module")
    with patch.object(renewal_workflow, "require_module", wraps=renewal_workflow.require_module) as require:
        renewed = workflow.renew_loan(owner, loan)

    require.assert_called_once_with(space, "request_workflow")
    assert type(renewed) is HardwareRequest
    assert (renewed.pk, renewed.renewal_count) == (loan.pk, 1)


def test_renewal_checks_self_service_policy_for_owner_and_skips_it_for_staff():
    space, owner, _, _, loan, policy, _ = setup_loan("mf-renew-self-gate", linked=False)
    account_only(space)
    assert policy.account_self_renewal is False
    staff = manager(space)
    previous = loan.return_due_at
    audit_count = AuditLog.objects.count()

    with patch.object(renewal_workflow, "require_self_renewal_allowed",
                      wraps=renewal_workflow.require_self_renewal_allowed) as require:
        with pytest.raises(SurfaceOff) as refused:
            workflow.renew_loan(owner, loan)
        require.assert_called_once_with(space, MakerspaceLoanPolicy.for_makerspace(space))
        require.reset_mock()
        loan.refresh_from_db()
        assert (loan.renewal_count, loan.return_due_at, AuditLog.objects.count()) == (0, previous, audit_count)
        renewed = workflow.renew_loan(staff, loan, staff=True)
        require.assert_not_called()

    assert type(refused.value) is SurfaceOff
    assert (refused.value.status_code, refused.value.detail) == (404, {
        "code": "module_disabled", "module": "membership", "detail": "membership is turned off for this makerspace.",
    })
    assert type(renewed) is HardwareRequest
    due = previous + timedelta(days=policy.loan_renewal_days)
    assert (renewed.pk, renewed.renewal_count, renewed.return_due_at) == (loan.pk, 1, due)
    log = request_audit("request.renewed", loan).get()
    assert (log.makerspace_id, log.actor_id, log.meta) == (space.pk, staff.pk, {
        "old_return_due_at": previous.isoformat(), "return_due_at": due.isoformat(),
        "renewal_count": 1, "staff": True,
    })
    assert log.meta["staff"] is True


def test_renewal_overflow_refuses_with_exact_code_and_keeps_stored_due_date():
    space, owner, _, _, loan, policy, _ = setup_loan("mf-renew-overflow")
    previous = loan.return_due_at
    audit_count = AuditLog.objects.count()

    with patch.object(renewal_workflow, "add_local_days", side_effect=OverflowError) as add_days:
        with pytest.raises(ValidationError) as caught:
            workflow.renew_loan(owner, loan)

    add_days.assert_called_once_with(space, previous, policy.loan_renewal_days)
    assert type(caught.value) is ValidationError
    assert (caught.value.status_code, caught.value.detail) == (400, {
        "code": "due_date_out_of_range", "detail": "The renewed due date exceeds the supported range.",
    })
    loan.refresh_from_db()
    assert (loan.renewal_count, loan.return_due_at, AuditLog.objects.count()) == (0, previous, audit_count)
