"""The desk must be able to name the missing scan or photo (screens-09 F1). No database needed."""

from types import SimpleNamespace

import pytest

from apps.hardware_requests import kiosk_online_commands as online
from apps.hardware_requests import workflow_errors as errors
from apps.hardware_requests.kiosk_serializers import KioskWorkLineSerializer
from apps.hardware_requests.kiosk_views import KioskOnlineCommandView


def _refuse(exc):
    view = KioskOnlineCommandView()
    view.request, view.args, view.kwargs = SimpleNamespace(user=None), (), {}
    view.headers = {}
    return view.handle_exception(exc)


@pytest.mark.parametrize(("exc", "status", "code", "reason"), [
    (errors.RequestValidationError("Scan it.", replay_code="qr_mismatch"), 400, "validation_error", "qr_mismatch"),
    (errors.RequestValidationError("Old.", replay_code="qr_revoked"), 400, "validation_error", "qr_revoked"),
    (errors.InvalidTransition("Twice.", replay_code="qr_mismatch"), 409, "invalid_transition", "qr_mismatch"),
])
def test_an_online_refusal_names_its_reason_beside_the_unchanged_code(exc, status, code, reason):
    response = _refuse(exc)
    assert response.status_code == status
    assert (response.data["code"], response.data["reason"]) == (code, reason)


def test_a_refusal_without_a_reason_keeps_its_old_shape():
    response = _refuse(errors.RequestValidationError("Bad."))
    assert response.data == {"detail": "Bad.", "code": "validation_error"}


def test_a_work_line_says_only_whether_each_unit_needs_its_label():
    line = {"item_id": 1, "label": "Meter", "quantity": 2, "returned": 0, "requires_asset_qr": True, "asset_tag": "SECRET"}
    assert KioskWorkLineSerializer(line).data == {
        "item_id": 1, "label": "Meter", "quantity": 2, "returned": 0, "requires_asset_qr": True}


def test_return_kit_rows_name_their_line_so_a_part_return_can_be_counted(monkeypatch):
    item = SimpleNamespace(pk=5, issue_checklist=[{"key": "bits"}], issued_quantity=2,
                           returned_quantity=0, damaged_quantity=0, missing_quantity=0)
    request = SimpleNamespace(status="issued", items=SimpleNamespace(all=lambda: [item]))
    monkeypatch.setattr(online.kits, "return_expectations",
                        lambda *_: [{"key": "bits", "per_unit": 3, "quantity": 6}, {"key": "lid", "per_unit": 1, "quantity": 1}])
    assert [(row["key"], row["item_id"]) for row in online._return_components(request)] == [("bits", 5), ("lid", None)]
