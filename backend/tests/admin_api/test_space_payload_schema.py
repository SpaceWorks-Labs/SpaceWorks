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
