"""SWITCH-MATRIX regressions: routes the whole-API crawl found answering 500."""

import json
from pathlib import Path

import pytest
from django.urls import reverse

from tests.modules.switch_matrix_helpers import MODULE_KEYS, fill, live_space, probe, root_client

pytestmark = pytest.mark.django_db


def test_oidc_sign_in_route_reaches_its_handler_with_the_slug_and_validates_the_body():
    # Was TypeError -> 500 for every OIDC sign-in: the route's `slug` kwarg reached `post(request)`.
    response = root_client().post(reverse("social-oidc", args=["acme"]), {}, format="json")
    assert (response.status_code, response.data["code"]) == (400, "invalid")


def test_certificate_signatory_detail_missing_event_is_typed_not_found():
    # DELETE resolves the event; collection handlers must never receive a detail slot.
    space = live_space("sx-signatory", MODULE_KEYS)
    client = root_client()
    url = reverse("events-programme-admin-certificate-signatory-detail", kwargs={"pk": 987654, "slot": 1})
    for method in ("get", "post", "patch", "put"):
        response = getattr(client, method)(url, {}, format="json")
        assert (response.status_code, response.data["code"]) == (405, "method_not_allowed")
        assert response["Allow"] == "DELETE"
    response = client.delete(url)
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert space.pk


def test_routes_that_ask_for_the_browser_session_refuse_a_client_without_one():
    """The census asks as a signed-in person, so this keeps the protection itself pinned."""
    routes = json.loads((Path(__file__).parent / "switch_matrix_session_bound.json").read_text(encoding="utf-8"))
    bare, space = root_client(verified=False), live_space("session-bound", MODULE_KEYS)
    answered = {}
    for route in routes:
        method, template = route.split(" ", 1)
        status, code, _named = probe(bare, method, fill(template, space))
        if (status, code) != (403, "permission_denied"):
            answered[route] = (status, code)
    assert routes and not answered, answered
