"""Enumerate the label adapter's real routes and joint module prerequisites."""
from uuid import uuid4

import pytest

from apps.devices.label_access import MODULES
from apps.devices.models import DeviceCommand, LabelPrintCommand, LabelPrintResult
from apps.devices.urls_7c import label_urlpatterns
from tests.devices.helpers_labels import label_case, signed_call, staff_path
from tests.inventory.qr_census_support_cx9_wp1r3c import rows
from tests.modules.switch_matrix_helpers import _methods
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import switch

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_print_batches]
OPS = tuple(sorted((entry.name, method) for entry in label_urlpatterns for method in _methods(entry.callback)))


def test_every_real_label_adapter_route_and_method_has_a_qr_consumer_case():
    assert set(OPS) == {("admin-label-command-list", "GET"), ("admin-label-command-list", "POST"),
        ("device-label-command-content", "GET"), ("device-label-command-result", "POST")}
    assert set(MODULES) == {"devices", "qr_print_batches"}


def snapshot():
    return rows(), {model._meta.label: list(model.objects.order_by("pk").values()) for model in (
        DeviceCommand, LabelPrintCommand, LabelPrintResult)}


@pytest.mark.parametrize("operation", OPS)
@pytest.mark.parametrize("key", MODULES)
def test_each_adapter_consumer_refuses_either_disabled_parent_and_restores_original_batch(operation, key):
    case = label_case("r3c-label-consumer", acknowledged=True)
    name, method = operation
    body = ({"device_id": str(case["device"].pk), "request_id": str(uuid4())}
            if name == "admin-label-command-list" else
            {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"})
    def call():
        if name == "admin-label-command-list":
            return getattr(case["client"], method.lower())(staff_path(case), body if method == "POST" else {}, format="json")
        return signed_call(case, f"devices:{name}", method=method, body=body if method == "POST" else None)
    def check(response):
        assert response_pair(response) == (201 if name == "admin-label-command-list" and method == "POST" else 200, None)
        assert case["batch"].items.count() == 2
        if name == "device-label-command-content":
            assert response["Content-Type"] == "application/zip"
            assert response["Cache-Control"] == "no-store"
        elif name == "device-label-command-result":
            assert LabelPrintResult.objects.filter(label_command=case["label"]).count() == 1
    before = snapshot()
    with rolled_back():
        check(call())
    assert snapshot() == before
    original = switch(case["space"], key)
    disabled = call()
    assert response_pair(disabled) == (404, "module_disabled")
    assert disabled.data["module"] == key
    assert snapshot() == before
    switch(case["space"], key, original=original)
    check(call())
    assert case["batch"].items.count() == 2
