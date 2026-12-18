"""A3 real owner application writes; public context remains an account utility."""
from datetime import timedelta
from zoneinfo import ZoneInfo

import base64

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a3 import (
    admission_switches, audit, command, cycle, member_foreign, member_no_standing,
    model, personal, prepare_admission, staff_world,
)
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
ALTERNATIVES = ("events.hackathons", "events.applications")


@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["get", "patch", "submit", "withdraw", "rsvp", "date-review"])
def test_member_application_retains_exact_owner_effect_and_refuses_switch_off(operation, native):
    space, _, _, rows = staff_world(native)
    app = prepare_admission(rows)
    actor, event = rows["membership"].user, rows["event"]
    client = personal(rows, native)
    # 486: the personal route requires the configured member audience. A person
    # without local membership gets membership_required, before application gates.
    foreign = member_foreign(native)
    method = operation if operation in ("get", "patch") else "post"
    route = "member-application-" + ("detail" if operation in ("get", "patch") else operation)
    kwargs, body = {"makerspace_id": space.pk, "pk": event.pk}, {}
    if operation == "submit":
        app.registration = rows["registration"]
        app.registration.status = "pending_approval"
        app.registration.save(update_fields=["status"])
        app.save(update_fields=["registration"])
    if operation in ("patch", "submit"):
        body = command(event_date_revision=event.event_date_revision,
            form={"schema_version": 2, "form_id": "application", "revision": 1}, answers={},
            derivations={}, save_choices={}, saved_detail_versions={}, coc={"revision": 1, "accepted": True})
    elif operation != "get":
        app.state, app.registration = "offered" if operation == "rsvp" else "submitted", rows["registration"]
        app.rsvp_due_at = timezone.now() + timedelta(minutes=30)
        app.save(update_fields=["state", "registration", "rsvp_due_at"])
        rows["registration"].status = "pending_approval"
        rows["registration"].save(update_fields=["status"])
        body = command(**({"reason_code": "participant_withdrew"} if operation == "withdraw" else
            {"decision": "accept"} if operation == "rsvp" else {"confirmed": True,
            "event_date_revision": event.event_date_revision,
            "as_of_date": event.starts_at.astimezone(ZoneInfo(event.timezone_name)).date().isoformat()}))

    def inspect(response):
        app.refresh_from_db()
        expected_state = {"get": "draft", "patch": "draft", "submit": "submitted", "withdraw": "withdrawn",
                          "rsvp": "confirmed", "date-review": "submitted"}[operation]
        assert (response.data["id"], response.data["event_id"], response.data["state"], app.state) == (
            app.pk, event.pk, expected_state, expected_state)
        assert app.version == (1 if operation == "get" else 2)
        if operation != "get":
            action = {"patch": "application_saved", "submit": "application_submitted", "withdraw": "application_withdrawn",
                      "rsvp": "application_confirmed", "date-review": "application_date_reviewed"}[operation]
            assert audit(rows, "event.hackathon." + action, app, actor).count() == 1
            assert model("EventCommandReceipt").objects.filter(event=event, actor=actor,
                operation_uuid=body["operation_id"]).count() == 1
        if operation in ("submit", "withdraw", "rsvp"):
            app.registration.refresh_from_db()
            assert app.registration.status == {"submit": "pending_approval", "withdraw": "cancelled", "rsvp": "registered"}[operation]
        if operation in ("patch", "submit"):
            import json
            assert json.loads(app.answers_snapshot) == {"version": 2, "form_id": "application", "form_revision": 1, "answers": []}

    gates = (*admission_switches(member=True), ("membership", (403, "membership_required")))
    cycle(space, client, route, kwargs, body, inspect, gates=gates, method=method,
        foreign=foreign, outsider=member_no_standing(space), alternatives=ALTERNATIVES)


@pytest.mark.parametrize("native", [False, True])
def test_public_context_keeps_application_and_capability_projection_across_admission_alternatives(native):
    space, _, _, rows = staff_world(native)
    prepare_admission(rows)
    event, client = rows["event"], personal(rows, native)
    event.registration_audience = "accounts"
    event.save(update_fields=["registration_audience"])
    # 486: a token is public discovery to any active person; no tenant grant is required.
    def inspect(response):
        assert (response.data["event"]["id"], response.data["makerspace"]["id"]) == (event.pk, space.pk)
        assert response.data["eligibility"] == {"eligible": True, "reason": None}
        assert response.data["application_form"]["form_id"] == "application"
    def public(response, enabled, refusal):
        assert response_pair(response) == ((200, None) if enabled else refusal)
        if enabled:
            inspect(response)
    # Kind changes when the hackathon alternative is disabled; assert live identity,
    # form and eligibility rather than freezing the other capability's projection.
    cycle(space, client, "public-context", {"public_token": event.public_token}, {}, inspect,
        gates=(*admission_switches(member=True), ("events.account_registration", (400, "invalid_input"))),
        method="get", alternatives=ALTERNATIVES,
        foreign=member_foreign(native), outsider=public, restored=inspect)
