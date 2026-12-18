"""EVT-GAP-C: the registration form editor and validator by event state (decision 1172).

Live proof: `test_form_routes_cx11a_a3.py`. A published event takes the dry-run validation (no write) and the PUT (one revision,
one `event.form_revised` audit row, version + 1). A cancelled or completed event is TERMINAL: the dry-run validation (read-only)
still answers 200, and the PUT refuses 409 `invalid_transition` ("Terminal events cannot be updated.") and writes nothing.
"""
import pytest

from tests.events.route_helpers_cx11a_a3 import audit, command, form_schema, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def _world(status):
    space, client, _foreign, rows = staff_world(False)
    event = rows["event"]
    event.status = status
    event.save(update_fields=["status"])
    return client, rows, event, {"pk": event.pk, "form_key": "registration"}, form_schema("evtgc-registration")


def test_form_put_and_validate_apply_on_a_published_event():
    client, rows, event, kwargs, schema = _world("published")
    initial = event.version
    validated = send(client, "admin-form-validate", kwargs, {"schema": schema, "sample_answers": {}})
    assert response_pair(validated) == (200, None), validated.data
    assert validated.data == {"valid": True, "visible_question_ids": [], "errors": {}}
    assert model("EventFormRevision").objects.filter(event=event, form_key="registration").count() == 0
    saved = send(client, "admin-form-detail", kwargs, command(initial, schema=schema), "put")
    assert response_pair(saved) == (200, None), saved.data
    assert (saved.data["form_key"], saved.data["version"]) == ("registration", initial + 1)
    event.refresh_from_db()
    assert event.custom_form == schema
    assert audit(rows, "event.form_revised", event).count() == 1


@pytest.mark.parametrize("status", ["cancelled", "completed"])
def test_form_put_is_refused_on_a_terminal_event_but_validate_stays_read_only(status):
    client, rows, event, kwargs, schema = _world(status)
    initial = event.version
    validated = send(client, "admin-form-validate", kwargs, {"schema": schema, "sample_answers": {}})
    assert response_pair(validated) == (200, None), validated.data
    assert validated.data == {"valid": True, "visible_question_ids": [], "errors": {}}
    saved = send(client, "admin-form-detail", kwargs, command(initial, schema=schema), "put")
    assert response_pair(saved) == (409, "invalid_transition"), saved.data
    event.refresh_from_db()
    assert (event.version, event.custom_form == schema) == (initial, False)
    assert not model("EventFormRevision").objects.filter(event=event, form_key="registration").exists()
    assert audit(rows, "event.form_revised", event).count() == 0
