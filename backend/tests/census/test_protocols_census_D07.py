"""Decision 581 dispositions are assertions; other D07 obligations stay live."""
import pytest
from rest_framework.test import APIRequestFactory
from django.views.generic import TemplateView
from django.test import override_settings

from tests.census.adapters.d07_protocols import allowed_methods, protocol_cases, protocol_keys, protocol_path
from tests.census.adapters.d07_source import consumes_body
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import answer, operations
from tests.census.test_objects_census_D07 import object_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]


@pytest.mark.parametrize("op,kind,allowed", [
    pytest.param(op, kind, allowed, id=op.method + ":" + op.path + ":" + kind)
    for op, kind, allowed in protocol_cases()])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_non_drf_write_methods_have_exact_protocol_responses(op, kind, allowed, transport, object_world):
    client = object_world.clients[transport]
    path = protocol_path(op)
    if kind in {"oauth-consent", "oauth-throttle"}:
        from tests.census.adapters.d07_protocols import assert_oauth_protocol
        with no_domain_writes(route_name=op.bare_name):
            assert_oauth_protocol(client, op, kind, path)
        return
    with override_settings(CONTROL_PLANE_PROXY=False, CONTROL_PLANE_TUNNEL=False), no_domain_writes(route_name=op.bare_name):
        baseline = client.get(path) if kind == "docs-root" else None
        response = getattr(client, op.method.lower())(path, {}, format="json", REMOTE_ADDR="203.0.113.25")
    if kind == "control-host":
        assert answer(response) == (404, None)
        assert response["Content-Type"] == "text/plain"
        assert response.content == b"Not found."
        assert response.has_header("Location") is False
        assert response.has_header("Allow") is False
    elif kind == "docs-root":
        assert answer(response) == (200, None)
        assert response["Content-Type"] == "text/html"
        assert response.has_header("Allow") is False
        assert baseline.status_code == 200
        assert response.content == baseline.content
        assert b'window.location.replace' in response.content
    else:
        assert kind == "method-rejected"
        assert answer(response) == (405, None)
        assert response["Allow"] == ", ".join(allowed)
        assert response.content == b""


def test_every_reviewed_non_drf_mount_keeps_all_four_write_assertions(record_property):
    from tests.census.adapters.d07_protocols import PROTOCOL_REASONS, WRITE_METHODS
    live = {op.key for op in operations(api_only=False)}
    cases = protocol_cases()
    record_property("D07_non_drf_write_protocols", len(cases))
    assert all(reason.strip() for reason in PROTOCOL_REASONS.values())
    assert protocol_keys() <= live
    roots = [op for op, kind, _allowed in cases if kind == "docs-root"]
    assert {op.method for op in roots} == WRITE_METHODS
    assert {op.path for op in roots} == {"/"}
    assert len(roots) == 4
    non_drf = {op.key for op in operations(api_only=False)
               if getattr(op.callback, "cls", None) is None and op.method in WRITE_METHODS}
    assert non_drf == protocol_keys(), ("Every non-DRF write needs an exact protocol assertion", sorted(non_drf - protocol_keys()))


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_django_get_only_dispatch_rejection_includes_the_implicit_head(method):
    callback = TemplateView.as_view()
    response = callback(APIRequestFactory().generic(method, "/census-protocol-control"))
    assert response.status_code == 405
    assert getattr(response, "data", None) is None
    assert allowed_methods(callback) == ("GET", "HEAD", "OPTIONS")
    assert response["Allow"] == "GET, HEAD, OPTIONS"
    assert response.content == b""


def test_bodyless_source_classification_distinguishes_input_and_output_serializers():
    from apps.bookings.views_admin_space_detail import BookableSpaceImageDeleteView
    from apps.events.views_admin_image import EventImageView
    from apps.events.submissions.views_base import PrivateSubmissionView

    assert consumes_body(BookableSpaceImageDeleteView.delete) is False
    assert consumes_body(EventImageView.delete) is False
    assert consumes_body(PrivateSubmissionView.initial) is True
