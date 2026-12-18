import pytest

from tests.card_designs.flow_cd_world import build, override, send

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("file", [
    {"kind": "swe-id-card-design", "settings": {"widthMm": "wide"}},
    {"kind": "yuyu-id-card-design", "settings": {"elementPositions": []}},
    {"kind": "spaceworks-card-design", "version": 2, "document": []},
    {"kind": "spaceworks-card-design", "version": 2, "document": {"front": "x"}},
    {"kind": "spaceworks-card-design", "version": 2, "document": {"watermark": 1}},
    {"kind": "spaceworks-card-design", "version": 2, "document": {"front": {"layers": ["layer"]}}},
])
def test_malformed_design_import_returns_a_file_error_without_saving(file):
    w = build("invalid-design-file")
    design = override(w)
    response = send(w.sm, "admin-card-design-import", {"pk": design.pk}, {"file": file})
    assert response.status_code == 400
    assert set(response.data) == {"file"}
    assert response.data["file"].code == "invalid"
    assert type(design).objects.get(pk=design.pk).revision == design.revision


def test_template_image_with_a_non_string_media_type_returns_a_file_error():
    w = build("template-media-type")
    design = override(w)
    response = send(w.sm, "admin-card-template-import", {"makerspace_id": w.space.pk}, {
        "file": {"format": "spaceworks.card-template", "format_version": 1, "document": design.document,
                 "assets": [{"ref": "ref:1", "kind": "image", "content_type": [], "data_base64": ""}]},
    })
    assert (response.status_code, response.data["file"].code) == (400, "invalid")
