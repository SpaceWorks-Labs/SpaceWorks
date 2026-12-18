from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.hardware_requests import (
    handover_workflow, renewal_workflow, request_workflow, return_workflow, self_checkout_returns,
)
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.workflow_errors import InvalidTransition, RequestValidationError
from tests.return_helpers import make_space


def translated(message):
    return {"Pending Approval": "Awaiting decision", "Partially Returned": "Some items returned"}.get(
        message, f"translated: {message}",
    )


@pytest.mark.django_db
@pytest.mark.parametrize(("module", "invoke", "status", "message"), [
    (request_workflow, lambda row: request_workflow.accept_request(None, row), "partially_returned",
     "translated: Cannot accept hardware request with status some items returned."),
    (handover_workflow, lambda row: handover_workflow.assign_box(None, row, ""), "pending_approval",
     "translated: Cannot assign box for hardware request with status awaiting decision."),
    (return_workflow, return_workflow._require_returnable, "pending_approval",
     "translated: Cannot return hardware request with status awaiting decision."),
])
def test_workflows_translate_human_status_names_in_conflicts(monkeypatch, module, invoke, status, message):
    monkeypatch.setattr(module, "gettext", translated)
    if hasattr(module, "locked_request"):
        monkeypatch.setattr(module, "locked_request", lambda row: row)
    space = make_space("fp2-workflow-copy")
    with pytest.raises(InvalidTransition) as refusal:
        invoke(HardwareRequest(makerspace=space, status=status))
    response = workflow_exception_handler(refusal.value, {})
    assert response.status_code == 409
    assert response.data == {"code": "invalid_transition", "detail": message}


def test_self_return_validation_translates_remark_requirement(monkeypatch):
    monkeypatch.setattr(self_checkout_returns, "gettext", translated)
    with pytest.raises(RequestValidationError) as refusal:
        self_checkout_returns.return_tool(None, None, "", evidence_id=None, remark="")
    response = workflow_exception_handler(refusal.value, {})
    assert response.status_code == 400
    assert response.data == {"code": "validation_error", "detail": "translated: Return remark is required."}


def test_renewal_refusal_translates_detail_with_the_same_code(monkeypatch):
    monkeypatch.setattr(renewal_workflow, "gettext", translated)
    with pytest.raises(ValidationError) as refusal:
        renewal_workflow.check_renewal(SimpleNamespace(status="returned"), None)
    assert refusal.value.status_code == 400
    assert refusal.value.detail == {
        "code": "loan_not_active", "detail": "translated: Only an issued loan with a due date can be renewed.",
    }
