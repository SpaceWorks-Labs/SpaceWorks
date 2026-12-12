"""Event venue, website, and submitted finance subjects for the D07 matrix."""
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from tests.census.adapters.d07_sweep_batch06_events import member, new_event


FINANCE = ("admin-event-stage-response-finance-detail", "GET")
VENUE = "admin-event-venue-fee"
CHARGE = "admin-event-venue-fee-charge"
CONTENT = "admin-event-website-content"
RELEASE = "admin-event-website-release"
DELAY = "admin-event-website-delay"
ASSETS = {("admin-event-website-asset-detail", method) for method in ("GET", "DELETE")}
WORKSHOP = "admin-event-workshop-machines"
CASES = ASSETS | {FINANCE, (VENUE, "GET"), (VENUE, "PUT"), (CHARGE, "POST"),
                 (CONTENT, "PUT"), (RELEASE, "POST"), (DELAY, "POST"), (WORKSHOP, "POST")}


def submitted_finance(world):
    # 1290 sweep: submit the addressed assignment using the participant's real form command; backend/apps/events/staged_forms/projections.py:29-53 and response_workflow.py:92-125
    from apps.events import services
    from apps.events.staged_forms import response_workflow, stage_workflow
    from apps.events.staged_forms.definition_models import EventStageForm
    from apps.events.staged_forms.serializers import StageResponseCommand
    from apps.events.staged_forms.trigger_service import Participant
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d02_workflow_worlds import envelope
    from tests.events.staged_forms.conftest import payload
    from tests.events.staged_forms.test_inline_submission import outer

    with boundary_tenant_write(world.space.pk):
        target = new_event(world, publish=True)
        author = member(world, "stage-finance")
        configured = stage_workflow.configure(event_id=target.pk, actor=world.actor, data=envelope(settings={
            "slug": "d07-finance-stage", "title": "D07 finance stage", "stage": "application",
            "due_after_seconds": 86400, "lock_on_next_stage": False, "reminder_offsets": [],
        }))
        stage = EventStageForm.objects.get(pk=configured["id"])
        schema = {"schema_version": 2, "form_id": str(stage.form_id), "revision": 1, "questions": [
            {"id": "answer", "type": "short_text", "label": "Answer", "required": True},
        ]}
        configured = stage_workflow.configure(event_id=target.pk, actor=world.actor, stage_form_id=stage.pk,
            data=envelope(stage.version, settings={}, schema=schema))
        stage_workflow.transition(event_id=target.pk, actor=world.actor, stage_form_id=stage.pk,
                                  data=envelope(configured["version"]), publish=True)
        stage.refresh_from_db()
        registration = services.register(target, member=author, actor=world.actor, staff_registration=True)
        env = SimpleNamespace(event=target, manager=world.actor, owner=author)
        with outer(env) as (event, locks):
            assignment = stage_workflow.activate_locked(
                definition=stage, subject=Participant(event, author.pk, registration, None), locks=locks)
        response = assignment.response
        facts = payload(stage)
        del facts["stage_form_id"]
        command = StageResponseCommand(data=envelope(response.version,
            expected_assignment_version=assignment.version, **facts))
        command.is_valid(raise_exception=True)
        values = command.validated_data
        prepared = response_workflow.prepare(response=response, actor=author, data=values,
                                             operation_id=values["operation_id"])
        response_workflow.save(event_id=response.event_id, actor=author, response_id=response.pk, data=values,
                               prepared=prepared)
    response.refresh_from_db()
    assert response.state == "submitted"
    # 1290 sweep: reuse this already-activated family in the generic factory; backend/apps/events/staged_forms/stage_workflow.py:114-139
    world.objects.update(event=target, d07_programme=target, registration=registration, stage_form=stage,
                         stage_assignment=assignment, response=response, form_revision=stage.current_revision)
    return response


def venue_command(world, target, name, method):
    # 1290 sweep: configure a fee for the real local payer and leave it awaiting charge; backend/apps/events/views_ticketing_money.py:70-107 and venue_fees.py:53-116
    from apps.events.venue_fees import configure
    from apps.payments.availability import charge_tracking_enabled

    payer = member(world, "venue-payer")
    body = {"payer_id": payer.pk, "mode": "custom", "basis": "flat", "amount": "12.00"}
    if method == "PUT":
        return body, (payer.pk, "configured", None)
    row = configure(target, actor=world.actor, payer=payer, mode="custom", basis="flat", amount=Decimal("12.00"))
    if name == VENUE:
        return None, (payer.pk, "configured", row.pk)
    charged = charge_tracking_enabled(world.space, "events")
    return None, (payer.pk, "charged" if charged else "free", row.pk)


@contextmanager
def website_storage():
    # 1290 sweep: keep the real journal, image conversion and private stream on one local object store; backend/apps/makerspaces/event_asset_work.py:65-89 and website_serving.py:30-47
    from apps.evidence import storage
    from apps.makerspaces import website_assets

    objects = {}

    def put(key, data, content_type):
        assert content_type == ("application/octet-stream" if key.startswith("staging/") else "image/webp")
        objects[key] = data

    def size(key):
        return len(objects[key]) if key in objects else None

    def delete(key):
        objects.pop(key, None)
        return True

    client = SimpleNamespace(get_object=lambda *, Bucket, Key: {"Body": BytesIO(objects[Key])})
    with patch.multiple(website_assets, _put=put, object_size=size, delete_object=delete), \
            patch.multiple(storage, _client=lambda: client, object_size=size):
        yield objects


def website_command(world, target, case, objects):
    # 1290 sweep: address the owned page, its actual revision, and the durable alias for a real session; backend/apps/events/services_website.py:120-138,213-242 and website_delays.py:14-43
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.events.services_website import save_content
    from apps.events.services_website_assets import upload_asset
    from apps.events.website_projection import project, window
    from tests.census.adapters.d07_state_builders import png_bytes

    name, _method = case
    bindings = {"pk": target.pk}
    starting = project(target)["revision"]
    if case in ASSETS:
        asset = upload_asset(target, actor=world.actor, alt_text="D07 website image", revision=starting,
                             file=SimpleUploadedFile("d07.png", png_bytes(), content_type="image/png"))
        return {**bindings, "asset_id": asset.pk}, None, objects[asset.object_key]

    # 1290 sweep: express session times in the website's event or series window; backend/apps/events/website_projection.py:14-20
    starts_at, _ = window(target)
    session = {"slug": "d07-workshop", "title": "D07 session",
               "starts_at": starts_at.isoformat(),
               "ends_at": (starts_at + timedelta(minutes=30)).isoformat(), "visibility": "published"}
    body = {"revision": starting, "sections": [], "sessions": [session]}
    if name == CONTENT:
        from apps.events.models_website import EventPage

        # 1273 lane 5: the first save of a target with no page row creates it at the model's default revision, then bumps it once
        first = EventPage._meta.get_field("revision").default
        return bindings, body, ((starting + 1 if starting else first + 1), session["slug"])
    target = save_content(target, actor=world.actor, data=body)
    page = project(target)
    revision = page["revision"]
    if name == RELEASE:
        return bindings, {"released": True, "revision": revision}, revision + 1
    return {**bindings, "slug": session["slug"]}, {
        "revision": revision, "session_id": page["sessions"][0]["session_id"], "delay_minutes": 10,
    }, (revision + 1, session["slug"])


def command(op, world, objects):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_sweep_batch07_equipment import machine_booking

    name, method = case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        target = new_event(world, publish=name == RELEASE)
        if name in {VENUE, CHARGE}:
            body, witness = venue_command(world, target, name, method)
            return {"pk": target.pk}, body, witness
        if name == WORKSHOP:
            booking = machine_booking(world, target.starts_at, target.ends_at)
            return {"event_id": target.pk}, {"booking_id": booking.pk}, booking
    return website_command(world, target, case, objects)


def assert_control(op, response, witness):
    # 1290 sweep: tie the successful projection to its actual fee, submitted revision, website asset or linked booking; backend/apps/events/views_ticketing_money.py:70-107, views_website_admin.py:68-141 and views_machine_booking_links.py:129-138
    name, method = case = op.bare_name, op.method
    if case in ASSETS:
        if method == "GET":
            assert response.content == witness and response["Content-Type"] == "image/webp"
            assert response["Cache-Control"] == "private, no-store"
        return
    data = response.data
    if case == FINANCE:
        assert (data["response_id"], data["response_revision"], data["projection"]) == (
            witness.pk, witness.current_submitted_revision.revision, "finance")
    elif name in {VENUE, CHARGE}:
        payer_id, state, fee_id = witness
        assert (data["payer"], data["status"], data["mode"]) == (payer_id, state, "custom")
        assert bool(data["payment_id"]) is (state == "charged")
        if fee_id is not None:
            assert data["id"] == fee_id
    elif name == WORKSHOP:
        assert (data["current_booking_id"], data["machine_id"], data["state"]) == (
            witness.pk, witness.space.machine_id, "linked")
    elif name == RELEASE:
        assert (data["revision"], data["released"]) == (witness, True)
    else:
        revision, slug = witness
        assert data["revision"] == revision
        assert [(row["slug"], row["delay_minutes"]) for row in data["sessions"]] == [
            (slug, 10 if name == DELAY else 0)]
