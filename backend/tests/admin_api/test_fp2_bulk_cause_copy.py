from rest_framework.exceptions import NotFound, ValidationError

import pytest

from apps.admin_api import bulk_decisions
from apps.hardware_requests.workflow_errors import InvalidTransition


@pytest.mark.parametrize(("error", "expected"), [
    (InvalidTransition("Conflict detail."), "translated: Conflict detail."),
    (NotFound(), "not_found"),
    (ValidationError({"code": "example", "detail": "Already translated."}),
     {"code": "example", "detail": "Already translated."}),
])
def test_bulk_failure_translates_plain_cause_and_preserves_typed_causes(monkeypatch, error, expected):
    monkeypatch.setattr(bulk_decisions, "gettext", lambda message: f"translated: {message}")
    with pytest.raises(bulk_decisions.BulkFailed) as refusal:
        with bulk_decisions._bulk_row(42):
            raise error
    assert refusal.value.status_code == 409
    assert refusal.value.detail == {
        "code": "bulk_failed", "cause": expected, "failed_id": 42,
        "detail": "translated: Nothing was changed: one item could not be decided.",
    }
