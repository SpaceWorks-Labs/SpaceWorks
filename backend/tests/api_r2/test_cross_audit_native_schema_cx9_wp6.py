"""Declared upload sizes agree with the live serializer and generated OpenAPI shape."""
import pytest

from apps.evidence.serializers import EvidenceUrlRequestSerializer
from tests.api_r2.test_openapi_contract import document  # noqa: F401

pytestmark = pytest.mark.area_api_contract


@pytest.mark.parametrize("size", [1, 1048576])
def test_upload_size_schema_and_live_serializer_agree_at_positive_sizes(document, size):
    schema = document["components"]["schemas"]["EvidenceUrlRequest"]
    assert schema["properties"]["size"]["type"] == "integer"
    assert schema["properties"]["size"]["minimum"] == 1
    assert "size" not in schema.get("required", [])
    serializer = EvidenceUrlRequestSerializer(data={
        "size": size, "evidence_type": "issue", "content_type": "image/jpeg"})
    assert serializer.is_valid() is True, serializer.errors
    assert serializer.validated_data["size"] == size


@pytest.mark.parametrize("size,code,message", [
    (0, "min_value", "Ensure this value is greater than or equal to 1."),
    (-1, "min_value", "Ensure this value is greater than or equal to 1."),
    (True, "invalid", "A valid integer is required."),
    ("💥", "invalid", "A valid integer is required."),
])
def test_live_upload_size_refusal_keeps_exact_field_error(size, code, message):
    serializer = EvidenceUrlRequestSerializer(data={
        "size": size, "evidence_type": "issue", "content_type": "image/jpeg"})
    assert serializer.is_valid() is False
    assert serializer.errors == {"size": [message]}
    assert serializer.errors["size"][0].code == code
