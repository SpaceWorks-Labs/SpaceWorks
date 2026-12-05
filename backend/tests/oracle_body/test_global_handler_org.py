"""ORACLE-GLOBAL (decision 1236): the exception handler rewrites Django's stock lookup-miss text to the bare body.

`get_object_or_404` answers "No X matches the given query." while the refusals that hide a foreign or out-of-reach
row answer "Not found.". The handler now gives both the bytes a bare `NotFound()` gives, so a route that still mixes
the two cannot tell the caller which ids exist elsewhere. Statuses, codes and custom 404 messages are unchanged.
"""
import pytest
from django.http import Http404
from django.urls import reverse
from rest_framework import exceptions

from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.inventory.test_tracking_conversion_invflows import world
from tests.oracle_body.test_space_lookup_oracle_orb import MISSING, _qr, same

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]


def handled(exc):
    return workflow_exception_handler(exc, {"view": None, "request": None})


def test_the_stock_lookup_miss_text_is_rewritten_to_the_bare_not_found_body_org():
    bare = handled(exceptions.NotFound())
    for exc in (Http404("No QrCode matches the given query."), Http404("No hardware request matches the given query."),
                exceptions.NotFound("No Makerspace matches the given query.")):
        response = handled(exc)
        assert (response.status_code, response.data) == (404, {"detail": "Not found.", "code": "not_found"})
        assert repr(response.data) == repr(bare.data)
        assert response.data["detail"].code == "not_found"
    assert handled(Http404()).data == bare.data


def test_a_custom_404_message_and_a_typed_code_are_kept_org():
    for exc, detail, code in (
        (exceptions.NotFound("Claim not found."), "Claim not found.", "not_found"),
        (exceptions.NotFound("Gone.", code="claim_invalid"), "Gone.", "claim_invalid"),
        (Http404("No such page."), "No such page.", "not_found"),
        (exceptions.NotFound("No Makerspace matches the given query, sorry."), "No Makerspace matches the given query, sorry.", "not_found"),
    ):
        response = handled(exc)
        assert (response.status_code, str(response.data["detail"]), response.data["code"]) == (404, detail, code)


def test_a_non_404_with_the_same_text_is_untouched_org():
    response = handled(exceptions.PermissionDenied("No Makerspace matches the given query."))
    assert (response.status_code, response.data["detail"]) == (403, "No Makerspace matches the given query.")
    response = handled(exceptions.ValidationError({"detail": "No Makerspace matches the given query."}))
    assert response.status_code == 400


def test_a_route_still_on_the_stock_lookup_no_longer_tells_a_foreign_qr_from_a_missing_one_org(monkeypatch):
    import apps.boxes.access as access
    from django.shortcuts import get_object_or_404
    monkeypatch.setattr(access, "get_or_bare_404", get_object_or_404)  # the pre-1235 lookup, handler alone must close it
    home, _a, client, product = world(False, slug="org-qr-home")
    foreign, _b, _c, fproduct = world(False, slug="org-qr-foreign")
    mine, theirs = _qr(home, product), _qr(foreign, fproduct)
    same(client.get(reverse("qr-print", args=[theirs.pk])), client.get(reverse("qr-print", args=[MISSING])))
    assert client.get(reverse("qr-print", args=[MISSING])).json() == {"detail": "Not found.", "code": "not_found"}
    assert client.get(reverse("qr-print", args=[mine.pk])).status_code == 200


def test_a_route_still_on_the_stock_lookup_no_longer_tells_a_foreign_space_from_a_missing_one_org(monkeypatch):
    import importlib
    from django.shortcuts import get_object_or_404
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.modules.switch_matrix_object_helpers import client_for
    monkeypatch.setattr(importlib.import_module("apps.events.programme.views_insights"), "get_or_bare_404", get_object_or_404)
    home, foreign = live_space("org-ins-home", MODULE_KEYS), live_space("org-ins-foreign", MODULE_KEYS)
    client = client_for(staff_account(home, "org-ins-mgr", "space_manager"), home, False)
    url = reverse("events-programme-admin-space-insights")
    same(client.get(url, {"makerspace": foreign.pk}), client.get(url, {"makerspace": MISSING}))
    assert client.get(url, {"makerspace": home.pk}).status_code == 200


def test_an_out_of_reach_booking_answers_like_a_missing_booking_in_the_decision_access_org(monkeypatch):
    from apps.bookings import booking_authority
    from apps.events.booking_decision_access import authorized_booking
    from tests.machines.test_flow_audit_mach import _bookable, _live_booking
    actor, makerspace, space = _bookable("org-bk")
    booking = _live_booking(space)
    assert authorized_booking(actor, makerspace, booking.pk).pk == booking.pk  # home control (1215)
    monkeypatch.setattr(booking_authority, "can", lambda *a, **k: False)
    answers = []
    for pk in (booking.pk, MISSING):
        with pytest.raises((Http404, exceptions.NotFound)) as refused:
            authorized_booking(actor, makerspace, pk)
        response = handled(refused.value)
        answers.append((response.status_code, response.data["code"], str(response.data["detail"])))
    assert answers[0] == answers[1] == (404, "not_found", "Not found.")


def test_without_the_rewrite_the_stock_text_leaks_the_model_name_stubbed_twin_org(monkeypatch):
    import apps.hardware_requests.exceptions as handler_module
    monkeypatch.setattr(handler_module, "bare_lookup_miss", lambda response: response)
    assert str(handled(Http404("No QrCode matches the given query.")).data["detail"]) == "No QrCode matches the given query."
    assert handled(exceptions.NotFound()).data["detail"] == "Not found."


def test_the_events_object_sweep_member_status_does_not_depend_on_the_rewrite_org(monkeypatch):
    """Proof the 1236 rewrite is not behind a 404-vs-403 drift seen in test_sweep_events_obj_evtgb: same status with it off."""
    from tests.flows.test_sweep_events_obj_evtgb import OBJECTS, _call, _world
    name = "admin-event-invite-revoke"
    world = _world()
    pk = world["ids"][OBJECTS[name][1]]
    with_rewrite = _call(world["member"], name, pk)
    monkeypatch.setattr("apps.hardware_requests.exceptions.bare_lookup_miss", lambda response: response)
    assert _call(world["member"], name, pk) == with_rewrite
