"""A3 form GET/PUT/validation use real nested selectors and retained revisions."""
from contextlib import contextmanager

import pytest
from django.db import connection

from apps.events.credentials import preparation
from apps.events.programme import forms
from tests.events import route_helpers_cx11a_a3 as routes
from tests.events.route_helpers_cx11a_a3 import (
    audit, command, cycle, form_schema, missing_event, model, staff_world, switches,
)
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["get", "put", "validate"])
@pytest.mark.parametrize("kind", ["registration", "application", "volunteer", "mentor", "round", "track"])
def test_form_routes_retain_nested_definition_and_versioned_audit_across_each_gate(kind, operation, native, monkeypatch):
    assert connection.vendor == "postgresql"
    assert connection.get_autocommit() and not connection.in_atomic_block
    # These probes repeat an already-receipted command (or a read). They must
    # attempt no domain writes, and must not wrap preparation in a transaction.
    # Keep pass 27's production autocommit context and all cycle assertions.
    monkeypatch.setattr(routes, "rolled_back", no_domain_writes)
    space, client, foreign, rows = staff_world(native)
    event, schema = rows["event"], form_schema("a3-" + kind)
    selection, target, field = {}, event, "custom_form"
    features, alternatives = [], ()
    if kind == "application":
        target, field = rows["config"], "application_form"
        features, alternatives = ["events.hackathons", "events.applications"], ("events.hackathons", "events.applications")
    elif kind in ("volunteer", "mentor"):
        target, field = rows["posting"], "form_schema"
        if kind == "mentor":
            target = model("EventRolePosting").objects.create(event=event, makerspace=space, role="mentor",
                title="A3 mentor posting", opens_at=event.starts_at, closes_at=event.ends_at)
        selection, features = {"posting_id": target.pk}, ["events.volunteering" if kind == "volunteer" else "events.mentoring"]
    elif kind == "round":
        target, field = rows["mentor_round"], "form_schema"
        selection, features = {"round_id": target.pk}, ["events.mentor_rounds", "events.mentoring", "events.hackathons"]
    elif kind == "track":
        target, field = rows["track"], "form"
        selection, features = {"track_id": target.pk}, ["events.hackathons"]
    setattr(target, field, schema)
    target.save(update_fields=[field])
    kwargs = {"pk": event.pk, "form_key": kind}
    initial_version = event.version
    method = "post" if operation == "validate" else operation
    route = "admin-form-validate" if operation == "validate" else "admin-form-detail"
    body = {**selection, "schema": schema, "sample_answers": {}} if operation == "validate" else (
        command(event.version, **selection, schema=schema) if operation == "put" else selection)
    prepared, active_preparation, locked_resolutions = [], [], []
    original_prepare, original_resolve = preparation.prepare_event_credentials, forms.resolve_form

    @contextmanager
    def prepare_before_locks(event_ids):
        assert connection.get_autocommit() and not connection.in_atomic_block
        prepared.append(tuple(event_ids))
        with original_prepare(event_ids):
            active_preparation.append(tuple(event_ids))
            try:
                yield
            finally:
                assert active_preparation.pop() == tuple(event_ids)

    def resolve(*args, **kwargs):
        if kwargs.get("locked"):
            assert active_preparation == [(event.pk,)] and connection.in_atomic_block
            locked_resolutions.append(kwargs["key"])
        return original_resolve(*args, **kwargs)

    monkeypatch.setattr(preparation, "prepare_event_credentials", prepare_before_locks)
    monkeypatch.setattr(forms, "resolve_form", resolve)

    def inspect(response):
        target.refresh_from_db()
        if operation == "validate":
            assert response.data == {"valid": True, "visible_question_ids": [], "errors": {}}
            assert getattr(target, field) == schema
        else:
            assert (response.data["event_id"], response.data["form_key"], response.data["schema"]["form_id"]) == (
                event.pk, kind, "a3-" + kind)
            assert response.data["schema"] == getattr(target, field)
        revisions = model("EventFormRevision").objects.filter(event=event, form_key=kind)
        assert revisions.count() == (1 if operation == "put" else 0)
        assert audit(rows, "event.form_revised", event).count() == (1 if operation == "put" else 0)
        if operation == "put":
            revision = revisions.get()
            assert (revision.schema, revision.revision, revision.created_by_id) == (
                response.data["schema"], 2, rows["role"].member_id)
            assert model("EventCommandReceipt").objects.filter(event=event, operation_uuid=body["operation_id"]).count() == 1
            assert response.data["version"] == initial_version + 1

    gates = switches(*features)
    # The round provider always names its own disabled capability, including
    # when its independent mentoring or hackathon prerequisite is switched off.
    if kind == "round":
        gates = (gates[0], *((key, (404, "feature_disabled")) for key in features))
    cycle(space, client, route, kwargs, body, inspect, gates=gates, method=method,
        foreign=foreign, missing=missing_event(kwargs), alternatives=alternatives)
    assert bool(prepared) == (operation == "put")
    assert bool(locked_resolutions) == (operation == "put")
    assert active_preparation == []
    assert connection.get_autocommit() and not connection.in_atomic_block
