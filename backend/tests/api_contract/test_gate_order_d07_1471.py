"""Exact gate-order and concealment contracts for the D07 product fixes."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.devices.models import LabelPrintCommand
from apps.events.hackathons import review_workflow
from apps.events.judging.scoring_workflow import recuse_or_skip
from tests.accounts.account_factories import make_staff
from tests.devices.helpers import device_space, staff_client
from tests.devices.helpers_labels import label_case, staff_path
from tests.events.judging_world_cx11a_a2 import assignment, judge_role, open_round
from tests.events.route_helpers_cx11a_a3 import command, model, prepare_admission, send, staff_world
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.handout_roles import make_handout_member
from tests.module_helpers import disable_module
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
MISSING = 2147483647


@pytest.mark.parametrize("method", ["get", "post"])
def test_label_batch_action_gate_distinguishes_local_staff_from_an_outsider(method):
    case = label_case("gate-order-label", sent=method == "get")
    local = authenticated_client(make_handout_member("gate-order-label-handover", case["space"]))
    _, outsider = staff_client(device_space("gate-order-label-foreign"), "gate-order-label-outsider")
    path = staff_path(case)
    missing = reverse("devices:admin-label-command-list", args=[MISSING])
    with CaptureQueriesContext(connection) as queries:
        denied = getattr(local, method)(path)
        hidden = getattr(outsider, method)(path)
        absent = getattr(outsider, method)(missing)
    assert response_pair(denied) == (403, "permission_denied")
    assert response_pair(hidden) == response_pair(absent) == (404, "not_found")
    assert hidden.content == absent.content
    writes = [entry["sql"] for entry in queries.captured_queries
              if entry["sql"].lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))]
    assert writes == []

    if method == "get":
        result = case["client"].get(path)
        assert response_pair(result) == (200, None)
        assert [row["id"] for row in result.json()["results"]] == [str(case["label"].pk)]
    else:
        body = {"device_id": str(case["device"].pk), "request_id": str(uuid4())}
        result = case["client"].post(path, body, format="json")
        assert response_pair(result) == (201, None)
        label = LabelPrintCommand.objects.get(batch=case["batch"], request_id=body["request_id"])
        assert result.json()["id"] == str(label.pk)


@pytest.mark.parametrize("module", ["devices", "qr_print_batches"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_label_batch_module_off_answers_before_action_denial(module, method):
    case = label_case("gate-order-label-off")
    local = make_handout_member("gate-order-label-off-handover", case["space"])
    disable_module(case["space"], module)
    path = staff_path(case)
    denied = getattr(authenticated_client(local), method)(path)
    allowed = getattr(case["client"], method)(path)
    assert response_pair(denied) == response_pair(allowed) == (404, "module_disabled")
    assert denied.content == allowed.content
    assert denied.json() == {"code": "module_disabled", "module": module,
                             "detail": f"{module} is turned off for this makerspace."}


def test_adapter_and_machine_integration_feature_off_precedes_staff_action():
    case = adapter_case("gate-order-integration-off")
    space = case["space"]
    local = make_handout_member("gate-order-integration-handover", space)
    client = authenticated_client(local)
    key = "machines.integrations"
    space.enabled_features = [feature for feature in space.enabled_features if feature != key]
    space.save(update_fields=["enabled_features"])
    for path in (
        reverse("devices:admin-adapter-detail", args=[case["device"].pk]),
        reverse("devices:admin-machine-type-integration-list", args=[space.pk, case["machine"].machine_type_id]),
    ):
        response = client.get(path)
        assert response_pair(response) == (404, "feature_disabled")
        assert response.json() == {"code": "feature_disabled", "feature": key,
                                   "detail": f"{key} is turned off for this makerspace."}


def test_review_patch_conceals_peer_without_inserting_and_preserves_owner_replay():
    space, owner_client, _, rows = staff_world(False)
    event, owner = rows["event"], rows["role"].member
    application = prepare_admission(rows)
    # A submitted application carries its registration (constraint ha_submitted_registration), as in the a3 route tests.
    application.state, application.registration = "submitted", rows["registration"]
    application.save(update_fields=["state", "registration"])
    rows["registration"].status = "pending_approval"
    rows["registration"].save(update_fields=["status"])
    review = model("ApplicationReviewAssignment").objects.create(event=event, application=application, reviewer=owner)
    peer = make_staff(space, username="gate-order-review-peer", role_slug="event_manager", access_status="active")
    peer_client = client_for(peer, space, False)
    route = "admin-application-reviews"
    target = {"pk": event.pk, "review_id": review.pk}
    body = command(scores={"quality": 4}, notes="Private review")
    receipts = model("EventCommandReceipt").objects.filter(event=event, operation_uuid=body["operation_id"])

    with CaptureQueriesContext(connection) as queries:
        denied = send(peer_client, route, target, body, "patch")
        absent = send(peer_client, route, {**target, "review_id": MISSING}, body, "patch")
        # Exercise the transaction boundary independently of the HTTP preflight.
        with pytest.raises(Http404):
            review_workflow.submit(event_id=event.pk, review_id=review.pk, actor=peer, data=body)
    assert response_pair(denied) == response_pair(absent) == (404, "not_found")
    assert denied.content == absent.content
    assert [entry["sql"] for entry in queries.captured_queries
            if entry["sql"].lstrip().upper().startswith("INSERT ")] == []
    assert not receipts.exists()
    assert not model("ApplicationReview").objects.filter(assignment=review).exists()

    first = send(owner_client, route, target, body, "patch")
    replay = send(owner_client, route, target, body, "patch")
    assert response_pair(first) == response_pair(replay) == (200, None)
    assert first.content == replay.content
    assert (first.json()["id"], first.json()["version"], first.json()["state"]) == (review.pk, 2, "submitted")
    assert receipts.get().actor_id == owner.pk
    saved = model("ApplicationReview").objects.get(assignment=review)
    assert (saved.scores, saved.notes) == ({"quality": 4}, "Private review")


@pytest.mark.parametrize("operation", ["recuse", "skip"])
def test_peer_assignment_stale_version_is_concealed_but_owner_sees_conflict(operation):
    space, owner_client, _, rows = staff_world(False)
    owner = judge_role(rows)
    peer = make_staff(space, username="gate-order-judge-peer", role_slug="event_manager", access_status="active")
    judge_role({**rows, "role": SimpleNamespace(member=peer)})
    peer_client = client_for(peer, space, False)
    assigned = assignment(rows, open_round(rows), owner)
    route = "admin-judge-assignments-" + operation
    target = {"pk": rows["event"].pk, "assignment_id": assigned.pk}
    body = command(version=assigned.version + 1, reason="Declared reason")
    denied = send(peer_client, route, target, body)
    absent = send(peer_client, route, {**target, "assignment_id": MISSING}, body)
    assert response_pair(denied) == response_pair(absent) == (404, "not_found")
    assert denied.content == absent.content
    with pytest.raises(Http404):
        recuse_or_skip(target["pk"], assigned.pk, actor=peer, action=operation, data=body)
    stale = send(owner_client, route, target, body)
    assert response_pair(stale) == (409, "stale_version")
    assert stale.json() == {"code": "stale_version", "detail": "This item changed.", "fields": {},
                            "current_version": assigned.version}
