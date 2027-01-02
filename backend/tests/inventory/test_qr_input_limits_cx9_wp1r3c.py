"""Serializer/URL-driven input census; fixed and resource bounds retain exact errors."""
import pytest
from django.urls import reverse
from rest_framework import serializers

from apps.boxes import serializers as qr_serializers
from apps.boxes.models import Box
from apps.boxes.qr_lookup import EXTERNAL_VALUE_MAX_LENGTH
from apps.boxes.serializers_external import ExternalQrAssignSerializer
from apps.makerspaces.origin_scope_routes_catalog import BODY_SCOPED_ROUTES
from tests.inventory.qr_census_support_cx9_wp1r3c import (
    QR_CASES, operations, qr_request, rows, world,
)
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_management, pytest.mark.area_scanner]
SERIALIZERS = {
    "qr-boxes": qr_serializers.CreateBoxQrSerializer,
    "qr-containers": qr_serializers.CreateBoxQrSerializer,
    "qr-tools": qr_serializers.CreateToolQrSerializer,
    "qr-external-assign": ExternalQrAssignSerializer,
    "qr-resolve": qr_serializers.QrResolveSerializer,
    "qr-scan": qr_serializers.QrScanSerializer,
    "qr-rebind-target": qr_serializers.QrRebindTargetSerializer,
}


def test_each_payload_operation_has_a_serializer_census():
    assert set(operations("qr")) == QR_CASES
    assert set(SERIALIZERS) == {name for name, method in operations("qr")
        if method == "POST" and name != "qr-revoke"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", operations("qr"))
def test_every_required_input_field_is_refused_with_its_exact_field_code(native, operation):
    if operation[0] not in SERIALIZERS:
        # These two operations address a saved identity and take no input fields.
        assert operation in {("qr-print", "GET"), ("qr-revoke", "POST")}
        return
    space, _, client, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    fields = SERIALIZERS[operation[0]]().fields
    for key, field in fields.items():
        if field.read_only or not field.required:
            continue
        for value in ("missing", "blank") if isinstance(field, serializers.CharField) and not field.allow_blank else ("missing",):
            attempted = dict(body)
            attempted.pop(key, None)
            if value == "blank":
                attempted[key] = ""
            before = rows()
            with no_domain_writes():
                response = send(client, method, url, attempted)
            # Native selection resolves the authoritative tenant before DRF fields.
            if native and operation[0] in BODY_SCOPED_ROUTES and key == "makerspace_id":
                assert response_pair(response) == (403, "permission_denied")
                assert response.data == {"detail": "Makerspace target could not be resolved.",
                                         "code": "permission_denied"}
                assert rows() == before
                continue
            assert response_pair(response) == (400, None)
            assert set(response.data) == {key}
            assert [error.code for error in response.data[key]] == ["blank" if value == "blank" else "required"]
            assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", operations("qr"))
def test_every_unadvertised_qr_method_has_exact_405_and_no_write(native, operation):
    space, _, client, product, target, qr = world(native)
    _, url, body = qr_request(operation, space, product, target, qr)
    advertised = {method for name, method in operations("qr") if name == operation[0]}
    for method in sorted({"GET", "POST", "PUT", "PATCH", "DELETE"} - advertised):
        before = rows()
        with no_domain_writes():
            response = send(client, method, url, body)
        # GET carries query parameters, so body-scoped native admission refuses it.
        if native and method == "GET" and operation[0] in BODY_SCOPED_ROUTES:
            assert response_pair(response) == (403, "permission_denied")
            assert response.data == {"detail": "Makerspace target could not be resolved.",
                                     "code": "permission_denied"}
        else:
            assert response_pair(response) == (405, "method_not_allowed")
            assert response.data == {"detail": f'Method "{method}" not allowed.', "code": "method_not_allowed"}
        assert rows() == before


@pytest.mark.parametrize("native", [False, True])
def test_external_label_service_bound_is_exact_and_audits_only_success(native):
    space, _, client, _, target, _ = world(native)
    assert EXTERNAL_VALUE_MAX_LENGTH == 64
    for value, message in [("x" * 65, "QR code values can be at most 64 characters."),
                           ("bad\x1flabel", "QR code values cannot contain control characters.")]:
        before = rows()
        with no_domain_writes():
            response = send(client, "POST", reverse("qr-external-assign"), {
                "makerspace_id": space.pk, "product_id": target.pk, "value": value})
        assert response_pair(response) == (400, None)
        assert response.data == {"value": [message]}
        assert [error.code for error in response.data["value"]] == ["invalid"]
        assert rows() == before
    response = send(client, "POST", reverse("qr-external-assign"), {
        "makerspace_id": space.pk, "product_id": target.pk, "value": "Ω" * 64})
    assert response_pair(response) == (201, None)
    assert response.data["qr"]["external_value"] == "Ω" * 64


@pytest.mark.parametrize("native", [False, True])
def test_all_resolver_box_creation_aliases_share_the_real_quota_and_audit(native):
    aliases = [op for op in operations("qr") if SERIALIZERS.get(op[0]) is qr_serializers.CreateBoxQrSerializer]
    assert set(aliases) == {("qr-boxes", "POST"), ("qr-containers", "POST")}
    space, _, client, product, target, qr = world(native)
    space.resource_limit_overrides = {"boxes": 1}
    space.save(update_fields=["resource_limit_overrides"])
    for index, operation in enumerate(aliases):
        method, url, body = qr_request(operation, space, product, target, qr)
        body["label"] = f"Quota {index}"
        before = rows()
        response = send(client, method, url, body)
        assert response_pair(response) == ((201, None) if index == 0 else (409, "boxes_quota_reached"))
        if index:
            assert rows() == before
    assert Box.objects.filter(makerspace=space).count() == 1


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", [op for op in operations("qr")
    if SERIALIZERS.get(op[0]) is qr_serializers.CreateBoxQrSerializer])
@pytest.mark.parametrize("field", [field.name for field in Box._meta.fields
    if field.name in {"label", "location"}])
def test_box_aliases_refuse_one_character_over_each_real_model_column_bound(native, operation, field):
    space, _, client, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    body[field] = "Ω" * (Box._meta.get_field(field).max_length + 1)
    client.raise_request_exception = False
    before = rows()
    response = send(client, method, url, body)
    assert response_pair(response) == (400, None)
    assert set(response.data) == {field}
    assert [error.code for error in response.data[field]] == ["max_length"]
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", [op for op in operations("qr")
    if SERIALIZERS.get(op[0]) is qr_serializers.CreateBoxQrSerializer])
def test_box_alias_duplicate_label_is_a_field_refusal_without_orphan_qr_or_audit(native, operation):
    space, _, client, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    Box.objects.create(makerspace=space, label=body["label"])
    client.raise_request_exception = False
    before = rows()
    response = send(client, method, url, body)
    assert response_pair(response) == (400, None)
    assert set(response.data) == {"label"}
    assert [error.code for error in response.data["label"]] == ["unique"]
    assert rows() == before
