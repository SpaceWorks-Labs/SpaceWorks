"""The API schema must not promise the settings that only a space's managers receive."""
from drf_spectacular.generators import SchemaGenerator

from apps.admin_api.space_payload import MANAGER_ONLY_FIELDS, space_payload


def test_manager_only_settings_are_declared_but_optional():
    schemas = SchemaGenerator().get_schema(request=None, public=True)["components"]["schemas"]
    space = schemas["Makerspace"]
    assert set(MANAGER_ONLY_FIELDS) <= set(space["properties"])
    assert not set(MANAGER_ONLY_FIELDS) & set(space["required"])
    assert {"id", "name", "enabled_modules", "created_at"} <= set(space["required"])
    assert "required" not in schemas["PatchedMakerspace"]


def test_only_a_manager_receives_them():
    class Row:
        @property
        def data(self):
            return {"id": 1, **dict.fromkeys(MANAGER_ONLY_FIELDS, "x")}

    assert space_payload(Row(), False) == {"id": 1}
    assert space_payload(Row(), True) == Row().data


def test_the_list_declares_the_slim_rows_it_sends():
    document = SchemaGenerator().get_schema(request=None, public=True)
    body = document["paths"]["/api/v1/admin/makerspaces"]["get"]["responses"]["200"]["content"]["application/json"]
    row = document["components"]["schemas"]["MakerspaceListRow"]
    assert body["schema"]["type"] == "array"
    assert body["schema"]["items"]["$ref"].endswith("/MakerspaceListRow")
    assert [ref["$ref"].rsplit("/", 1)[1] for ref in row["oneOf"]] == ["Makerspace", "MakerspaceSwitcher"]
