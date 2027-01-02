import pytest
from rest_framework.exceptions import ValidationError
from uuid import uuid4

from apps.card_designs import default_templates, layout


@pytest.mark.parametrize(("field", "value", "error_field"), [
    ("x_mm", 10**400, "x_mm"),
    ("spans", [{"text": "Sample", "font_weight": []}], "spans"),
])
def test_invalid_card_layer_values_return_field_errors(field, value, error_field):
    document = default_templates.build("classic", "member_cards")
    text_layer = next(layer for layer in document["front"]["layers"] if layer["kind"] == "text")
    text_layer[field] = value
    with pytest.raises(ValidationError) as caught:
        layout.normalize_document(document)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {error_field: "invalid"})


@pytest.mark.parametrize(("field", "value"), [("groups", 7), ("guides", {"safe_mm": 10**400})])
def test_invalid_document_structure_returns_field_errors(field, value):
    document = default_templates.build("classic", "member_cards")
    (document["front"] if field == "groups" else document)[field] = value
    with pytest.raises(ValidationError) as caught:
        layout.normalize_document(document)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {field: "invalid"})


def test_signature_row_rejects_non_integer_slot_entries():
    document = default_templates.build_certificate("cert_spotlight")
    signatures = next(layer for layer in document["front"]["layers"] if layer["kind"] == "signature_row")
    signatures["slots"] = [[1]]
    with pytest.raises(ValidationError) as caught:
        layout.normalize_document(document)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"layers": "invalid"})


def test_certificate_checks_reject_transparent_numbers_and_hidden_qr_groups():
    document = default_templates.build_certificate("cert_laurel")
    front = document["front"]
    number = next(layer for layer in front["layers"] if layer["kind"] == "certificate_id")
    number["opacity"] = 0
    with pytest.raises(ValidationError) as caught:
        layout.normalize_document(document)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"layers": "invalid"})
    number["opacity"] = 100
    group_id = str(uuid4())
    next(layer for layer in front["layers"] if layer["kind"] == "verify_qr")["group"] = group_id
    front["layers"][0]["group"] = group_id
    front["groups"] = [{"id": group_id, "hidden": True}]
    with pytest.raises(ValidationError) as caught:
        layout.normalize_document(document)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"layers": "invalid"})
