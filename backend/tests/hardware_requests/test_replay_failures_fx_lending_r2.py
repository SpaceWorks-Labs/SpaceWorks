"""persona-fx-lending-r2 F1: a borrower refusal fails one handover; it is never an operator-authority failure.

The Station keeps (and stops) its queue on operator-authority codes and keeps the single handover on a domain code.
Before this change `RequesterBlocked` and `OverdueLoanBlock` were reported as `permission_revoked`, the operator code.
"""
from rest_framework.exceptions import NotAuthenticated, PermissionDenied

from apps.hardware_requests import workflow_errors as errors
from apps.hardware_requests.loan_eligibility import OverdueLoanBlock
from apps.hardware_requests.replay_failures import CATALOG, mapped_failure


def test_restricted_borrower_maps_to_its_own_domain_code():
    failure = mapped_failure(errors.RequesterBlocked("restricted"), "reviewed_issue")
    assert failure.code == "requester_blocked"
    assert failure.status == 403


def test_overdue_block_maps_to_its_own_domain_code():
    failure = mapped_failure(OverdueLoanBlock(), "reviewed_issue")
    assert failure.code == "overdue_block"
    assert failure.status == 403


def test_other_permission_refusals_still_report_the_operator_code():
    assert mapped_failure(PermissionDenied(), "reviewed_return").code == "permission_revoked"
    assert mapped_failure(NotAuthenticated(), "reviewed_return").code == "permission_revoked"


def test_borrower_codes_are_catalogued():
    assert {"requester_blocked", "overdue_block"} <= set(CATALOG)
