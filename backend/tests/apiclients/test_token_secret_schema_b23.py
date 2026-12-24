"""No route lets a token take or receive a secret (backend-B23 r2 F5); the walk is itself tested."""
import pytest
from drf_spectacular.generators import SchemaGenerator

from apps.apiclients import person_credential_routes as routes

from .token_secret_schema import EXEMPT, open_routes, route_names


def _schema(path, method, *, returns):
    body = {"type": "object", "properties": returns}
    return {"paths": {path: {method: {"responses": {"200": {"content": {"application/json": {"schema": body}}}}}}}}


@pytest.mark.parametrize("path,field,spec", [
    ("/api/v1/admin/things/", "secret", {"type": "string"}),
    ("/api/v1/admin/things/", "token", {"type": "string"}),
    ("/api/v1/admin/things/", "feed_url", {"type": "string", "readOnly": True}),
    ("/api/v1/member/things/", "feed_url", {"type": "string"}),
])
def test_the_walk_reports_a_new_route_that_returns_a_secret(path, field, spec):
    found = open_routes(_schema(path, "post", returns={field: spec}), {path: "new-thing"})
    assert found == [f"POST new-thing received {field}"]


def test_a_write_only_field_in_a_response_schema_is_not_a_secret_returned():
    path = "/api/v1/admin/things/"
    assert not open_routes(_schema(path, "post", returns={"password": {"writeOnly": True}}), {path: "new-thing"})


def test_no_route_lets_a_token_take_or_receive_a_secret():
    found = open_routes(SchemaGenerator().get_schema(request=None, public=True), route_names())
    assert not found, "Close these to tokens in person_credential_routes, or exempt each with why:\n" + "\n".join(found)


def test_the_device_enrolment_token_is_covered_by_its_name_rule(monkeypatch):
    schema, names = SchemaGenerator().get_schema(request=None, public=True), route_names()
    monkeypatch.setattr(routes, "STAFF_WRITE_NAME_PARTS",
                        tuple(part for part in routes.STAFF_WRITE_NAME_PARTS if part != "device-enrollment"))
    assert any("admin-device-enrollment-create received token" in line for line in open_routes(schema, names))


def test_no_exemption_is_left_over_from_a_route_that_changed():
    found = open_routes(SchemaGenerator().get_schema(request=None, public=True), route_names(), exempt={})
    stale = set(EXEMPT) - {(line.split()[1], line.split()[2], line.split()[3]) for line in found if line[0] != "?"}
    assert not stale, sorted(stale)


def test_every_exemption_says_why():
    assert all(direction in ("sent", "received") and reason for (_, direction, _), reason in EXEMPT.items())
