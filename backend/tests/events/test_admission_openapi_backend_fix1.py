"""Backend R1 finding 5: every installed HTTP fence exposes its typed 500."""
import pytest
from drf_spectacular.drainage import GENERATOR_STATS
from drf_spectacular.generators import SchemaGenerator

pytestmark = pytest.mark.area_events


@pytest.fixture(scope="module")
def schema_and_routes():
    GENERATOR_STATS.reset()
    generator = SchemaGenerator()
    document = generator.get_schema(request=None, public=True)
    return generator, document


def resolved(value, document):
    """Enum postprocessing may move the fixed code into a shared component."""
    while "$ref" in value or "allOf" in value:
        if "allOf" in value:
            assert len(value["allOf"]) == 1
            value = value["allOf"][0]
        else:
            parts = value["$ref"].removeprefix("#/").split("/")
            value = document
            for part in parts:
                value = value[part]
    return value


def test_all_installed_fenced_routes_document_the_fixed_admission_error(schema_and_routes):
    generator, document = schema_and_routes
    checked = set()
    for path, _path_regex, method, callback in generator.endpoints:
        cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
        if cls is None or not getattr(cls.dispatch, "_events_dispatch_entry", False):
            continue
        view = generator.create_view(callback, method)
        path = generator.coerce_path(path, method, view)
        operation = document["paths"][path][method.lower()]
        response = operation["responses"]["500"]
        body = response["content"]["application/json"]["schema"]
        assert body["required"] == ["detail", "code"], (path, method)
        assert body["additionalProperties"] is False
        code = resolved(body["properties"]["code"], document)
        assert (code["type"], code["enum"]) == ("string", ["events_admission_required"])
        assert body["properties"]["detail"]["type"] == "string"
        assert "events_admission_required" in response["description"]
        checked.add(cls.__module__)
    assert {"apps.events.views_ticketing_orders", "apps.events.views_admin_registrations",
            "apps.events.submissions.gallery_views"} <= checked


def test_the_mechanism_does_not_rewrite_ordinary_permission_or_switch_errors(schema_and_routes):
    _, document = schema_and_routes
    fenced = [operation for path in document["paths"].values() for operation in path.values()
              if isinstance(operation, dict) and "500" in operation.get("responses", {})
              and operation["responses"]["500"].get("description", "").endswith("(events_admission_required).")]
    assert fenced
    assert any("403" in operation["responses"] for operation in fenced)
    assert any("404" in operation["responses"] for operation in fenced)
    for operation in fenced:
        for status in ("403", "404"):
            if status in operation["responses"]:
                assert operation["responses"][status] != operation["responses"]["500"]
