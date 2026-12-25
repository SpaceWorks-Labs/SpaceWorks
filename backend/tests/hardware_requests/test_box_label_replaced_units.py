"""journeys-leads-2 r3 F4, without a database: a replaced box label is named as such, not as a wrong box."""
from types import SimpleNamespace as NS

import pytest

from apps.boxes.access import revoked_label_text
from apps.hardware_requests import handover_boxes, return_workflow
from apps.hardware_requests.replay_failures import mapped_failure
from apps.hardware_requests.workflow_errors import BoxValidationError, ReturnValidationError


@pytest.mark.parametrize("text, code", [(revoked_label_text(), "qr_revoked"), ("Unknown or inactive box.", "box_mismatch")])
def test_an_assignment_kept_offline_fails_with_the_real_reason(text, code):
    refusal = BoxValidationError(text, replay_code=handover_boxes.unmatched_box_reason(text))
    assert mapped_failure(refusal, "reviewed_issue").code == code
    assert mapped_failure(BoxValidationError("x"), "reviewed_issue").code == "box_mismatch"


@pytest.mark.parametrize("text, code", [(revoked_label_text(), "qr_revoked"), ("Scanned box does not match.", "box_mismatch")])
def test_a_return_kept_offline_fails_with_the_real_reason(monkeypatch, text, code):
    monkeypatch.setattr(return_workflow, "Box", NS(objects=NS(filter=lambda **k: NS(first=lambda: None))))
    monkeypatch.setattr(return_workflow, "unmatched_box_text", lambda *a: text)
    with pytest.raises(ReturnValidationError) as refused:
        return_workflow._matching_box(NS(makerspace=None, makerspace_id=1, assigned_box_id=3), "old")
    assert (str(refused.value), mapped_failure(refused.value, "reviewed_return").code) == (text, code)
