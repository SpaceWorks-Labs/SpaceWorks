"""Crew ordering, registration forms, and packaged badge designs."""
from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
from uuid import UUID, uuid5

from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import member, new_event


CREW = ("crew-reorder", "POST")
INSTALL = ("design-seed-install", "POST")
PDF = ("design-seed-preview", "POST")
FORMS = {("form-detail", "GET"), ("form-detail", "PUT"), ("form-validate", "POST")}
CASES = {CREW, INSTALL, PDF} | FORMS


@contextmanager
def artwork_io():
    # 1290 sweep: keep immutable seed artwork at the object-store seam while the product verifies the stored digest; backend/apps/events/certificates/seed_installation.py:56-90 and print_storage.py:19-48
    from unittest.mock import Mock, patch
    from apps.events.certificates import print_storage

    objects = {}
    client = Mock()

    def put(*, Bucket, Key, Body, ContentType, IfNoneMatch):
        assert Key.startswith("events/certificate-artwork/")
        assert Body.startswith(b"\x89PNG\r\n\x1a\n") and ContentType == "image/png" and IfNoneMatch == "*"
        assert objects.setdefault((Bucket, Key), Body) == Body

    def get(*, Bucket, Key):
        return {"Body": BytesIO(objects[Bucket, Key])}

    client.put_object.side_effect = put
    client.get_object.side_effect = get
    with patch.object(print_storage, "_client", return_value=client):
        yield


def form_control(case, world, event):
    # 1290 sweep: bind a real form key and a v2 document with its current editor revision; backend/apps/events/programme/views.py:65-97 and forms.py:60-146
    from apps.events.programme.forms import save_form
    from apps.forms_schema import validate_form_schema

    key = "registration"
    schema = {"schema_version": 2, "form_id": key, "revision": 1, "questions": [
        {"id": "institution", "type": "short_text", "label": "Institution", "required": False}]}
    bindings = {"form_key": key}
    if case[1] == "GET":
        saved = save_form(event, actor=world.actor, key=key, data=envelope(event.version, schema=schema))
        return bindings, None, {**saved, "form_notice": None}  # no age question in this form, so nothing to say (AC1)
    if case[1] == "PUT":
        saved = {"event_id": event.pk, "version": event.version + 1, "form_key": key,
                 "schema": {**validate_form_schema(schema), "revision": 1}}
        return bindings, envelope(event.version, schema=schema), saved
    return bindings, {"schema": schema, "sample_answers": {"institution": "Maker College"}}, {
        "valid": True, "visible_question_ids": ["institution"], "errors": {}}


def control(case, world):
    event = new_event(world, publish=case == CREW)
    bindings = {"pk": event.pk}
    if case in FORMS:
        selectors, body, witness = form_control(case, world, event)
        return {**bindings, **selectors}, body, None, witness
    if case == CREW:
        # 1290 sweep: reorder the entire real roster and assert the assigned positions; backend/apps/events/contributions/views_crew.py:92-101 and crew_workflow.py:216-226
        from apps.events.contributions import crew_workflow

        crew = [crew_workflow.add(event, actor=world.actor, member=member(world, "crew"), crew_role=role)
                for role in ("Workshop host", "Desk host")]
        ordered = [row.pk for row in reversed(crew)]
        return bindings, {"ids": ordered}, None, ordered
    # 1290 sweep: select a packaged badge using the actual ID, version, theme and stock; backend/apps/events/certificates/seed_views.py:22-52,69-118
    from apps.events.certificates.seeds import catalogue

    selection = {"kind": "badge", "theme": "light", "stock": "a6-portrait"}
    seed = next(row for row in catalogue(**selection) if row["seed_id"] == "badge-classic")
    body = {**selection, "seed_id": seed["seed_id"], "seed_version": seed["seed_version"]}
    if case == INSTALL:
        body.update(envelope(event.version))
        # 1290 sweep: compare the full installed document including its event-owned artwork IDs; backend/apps/events/certificates/seed_installation.py:53-100
        document = deepcopy(seed["document"])
        resources = {row["id"]: str(uuid5(UUID(body["operation_id"]), f'{event.pk}:{row["id"]}')) for row in seed["resources"]}
        for layer in document["layers"]:
            if layer["type"] == "image":
                layer["resource_id"] = resources[layer["resource_id"]]
        return bindings, body, None, (event, seed["stock"], document)
    return bindings, body, None, None


def assert_control(case, response, witness):
    if case == PDF:
        assert response.content.startswith(b"%PDF-") and response.content.rstrip().endswith(b"%%EOF")
        return
    data = response.data
    if case == CREW:
        assert [(row["id"], row["position"]) for row in data] == list(zip(witness, (1, 2)))
    elif case in FORMS:
        assert data == witness
    else:
        event, stock, document = witness
        assert (data["event_id"], data["event_version"], data["kind"], data["stock"]) == (
            event.pk, event.version + 1, "badge", stock)
        assert data["id"] > 0 and data["document"] == document
