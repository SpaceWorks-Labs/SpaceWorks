"""Draft replay retains HTTP creation status, not just the stored resource identity."""
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.accounts.models_activity import WebSessionActivityDay
from apps.audit.models import AuditLog
from apps.events.models import EventCommandReceipt
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_workflow_worlds import envelope, staged
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401
from tests.events.programme.integration.g2a_support import canonical_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {"apps.events.staged_forms.views_member.StageDraftView:POST": ("same", "changed")}


def _bound_draft(reference, assignment):
    from apps.events.staged_forms.transactions import draft_participation

    return {**reference, "_participation": draft_participation(assignment)}


def _draft(world, transport, *, legacy_receipt=False):
    staged(world)
    form, assignment, response = (world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    command = request(world, reverse("member-event-stage-draft", kwargs={
        "makerspace_id": world.space.pk, "pk": world.objects["event"].pk, "stage_form_id": form.pk}),
        transport=transport, values=envelope(form.version))
    different = command.changed({"expected_version": form.version + 1})
    audits = AuditLog.objects.filter(makerspace=world.space, actor=world.actor, action="event.stage_form.draft_created",
                                    target_id=str(assignment.pk))
    previous_audits = audits.count()
    first = command.send()
    assert (first.status_code, first.data) == (201, {"id": assignment.pk, "version": assignment.version,
        "state": "open", "response_id": response.pk, "response_version": response.version}), first.data
    receipt = EventCommandReceipt.objects.get(event=world.objects["event"], operation_uuid=command.body["operation_id"])
    assert receipt.actor_id == world.actor.pk
    assert receipt.response_reference == (first.data if legacy_receipt else _bound_draft(first.data, assignment))
    assert audits.count() == previous_audits + 1
    return command, different, first


def _assert_draft_generation_hidden(world, original, form):
    fresh = request(world, original.prepared.url, values=envelope(form.version))
    fresh.telemetry = original.telemetry
    for attempt in (original, fresh):
        before = attempt.effects()
        refused = attempt.send()
        assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
        assert "response_id" not in refused.data
        unchanged(before)
    assert not EventCommandReceipt.objects.filter(event_id=form.event_id, actor=world.actor,
        operation_uuid=fresh.body["operation_id"]).exists()


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_stage_draft_identical_retry_preserves_the_first_status_and_effects(replay_world, transport):
    command, _different, first = _draft(replay_world, transport)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data.get("code"), retry.content) == (201, None, first.content)
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_stage_draft_changed_version_under_the_same_key_is_a_typed_conflict(replay_world, transport):
    command, different, _first = _draft(replay_world, transport)
    before = command.effects()
    refused = different.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
    unchanged(before)


def test_stage_draft_replay_conceals_a_retired_form_like_a_missing_form(replay_world):
    from apps.events.staged_forms.stage_workflow import transition

    command, changed, _first = _draft(replay_world, "browser")
    form = replay_world.objects["stage_form"]
    retired = transition(event_id=form.event_id, actor=replay_world.actor, data=envelope(form.version),
                         stage_form_id=form.pk, publish=False)
    assert retired["state"] == "retired"
    missing_url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": replay_world.space.pk, "pk": form.event_id, "stage_form_id": form.pk + 90_000})
    missing = replace(command, prepared=replace(command.prepared, url=missing_url))
    before = command.effects()
    absent = missing.send()
    assert (absent.status_code, absent.data.get("code")) == (404, "not_found")
    unchanged(before)
    for retry in (command, changed):
        before = command.effects()
        refused = retry.send()
        assert (refused.status_code, refused.data) == (404, absent.data)
        unchanged(before)


def test_stage_draft_replay_rechecks_the_stored_response_owner_before_intent(replay_world):
    from django.db import transaction

    from apps.events.models import EventRegistration, HackathonApplication
    from tests.census.adapters.d02_team_world import _confirmed_peer

    command, changed, first = _draft(replay_world, "browser")
    new_owner = _confirmed_peer(replay_world, "stage-other-owner")
    assignment = replay_world.objects["stage_assignment"]
    response = replay_world.objects["response"]
    # Move both rows in one fixture transaction so the draft, assignment and
    # participation references agree under the database's ownership guards.
    links = {"owner_member": new_owner}
    if assignment.registration_id:
        links["registration"] = EventRegistration.objects.get(event=assignment.event, member=new_owner)
    if assignment.application_id:
        links["application"] = HackathonApplication.objects.get(event=assignment.event, member=new_owner)
    with transaction.atomic():
        assert type(assignment).objects.filter(pk=first.data["id"]).update(**links) == 1
        assert type(response).objects.filter(pk=first.data["response_id"]).update(owner_member=new_owner) == 1
    for retry in (command, changed):
        before = command.effects()
        refused = retry.send()
        assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
        assert "response_id" not in refused.data
        unchanged(before)


@pytest.mark.parametrize(("legacy_receipt", "prior_cancellation", "transfer_back"), [
    pytest.param(False, True, False, id="paid-replacement"),
    pytest.param(True, True, False, id="paid-replacement-legacy-receipt"),
    pytest.param(False, False, False, id="only-registration"),
    pytest.param(False, False, True, id="transfer-back"),
])
def test_transferred_stage_draft_reopens_for_the_current_registration(
    replay_world, monkeypatch, legacy_receipt, prior_cancellation, transfer_back,
):
    from decimal import Decimal

    from apps.events import transfers
    from apps.events.models import EventOrder
    from apps.events.services_registration import register
    from apps.events.services_registration_state import cancel_registration
    from apps.events.staged_forms.transactions import Context
    from apps.events.ticketing import create_ticket
    from tests.census.adapters.d02_replay import world_for
    from tests.events.checkin_helpers import make_event
    from tests.events.orders_helpers import order_payment, place, settings_for, settle_offline, verified

    actor, space = replay_world.actor, replay_world.space
    # One person records the offline money here: with the two-person check on, the charge would stay pending.
    space.enabled_features = sorted(
        (set(space.enabled_features) | {"events.account_registration", "events.transfers"}) - {"billing.maker_checker"})
    space.save(update_fields=["enabled_features"])
    event = make_event(space, title="Transfer with a retained stage draft", cancellation_cutoff_hours=0,
                       registration_audience="accounts", payment_amount=Decimal("10"))
    settings_for(event, transfers_allowed=True)
    removed = []
    if prior_cancellation:
        original = register(event, member=actor, actor=actor)
        cancelled = cancel_registration(original, actor=actor, member_cancel=True)
        assert cancelled.status == "cancelled"
        removed.append((cancelled.pk, "cancelled"))
    active = register(event, member=actor, actor=actor)
    assert active.status == "registered"
    # Decision 2246: a ticket is transferred only when nothing is owed on it.
    from apps.payments.models import Payment
    settle_offline(Payment.objects.get(makerspace=space, subject_type="event_registration",
                                       subject_id=active.pk, status="pending"), actor)
    world = replace(replay_world, objects={**replay_world.objects, "event": event})
    finish = Context.finish

    def finish_legacy(ctx, row, *, bind_draft=False, **extra):
        return finish(ctx, row, **extra)

    with monkeypatch.context() as scoped:
        if legacy_receipt:
            scoped.setattr(Context, "finish", finish_legacy)
        command, changed, first = _draft(world, "browser", legacy_receipt=legacy_receipt)
    form, assignment, response = (world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    assert (assignment.registration_id, assignment.application_id) == (active.pk, None)
    original_reference = first.data if legacy_receipt else _bound_draft(first.data, assignment)

    recipient = verified("stage-transfer-recipient")
    tokens = []
    monkeypatch.setattr(transfers, "send_offer", lambda transfer, token: tokens.append(token))
    offer = transfers.offer_transfer(active, actor=actor, to_email=recipient.email)
    token, = tokens
    moved = transfers.accept(token, user=recipient)
    offer.refresh_from_db()
    assignment.refresh_from_db()
    assert (moved.pk, moved.status, moved.member_id, offer.status) == (active.pk, "registered", recipient.pk, "accepted")
    assert (assignment.registration_id, assignment.owner_member_id, assignment.state) == (active.pk, actor.pk, "open")
    assert list(event.registrations.filter(member=actor).values_list("pk", "status")) == removed
    _assert_draft_generation_hidden(world, command, form)

    for retry in (command, changed):
        before = command.effects()
        refused = retry.send()
        assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
        assert "response_id" not in refused.data
        unchanged(before)
    receipt = EventCommandReceipt.objects.get(event=event, operation_uuid=command.body["operation_id"])
    assert receipt.response_reference == original_reference

    if transfer_back:
        transfers.offer_transfer(moved, actor=recipient, to_email=actor.email)
        replacement = transfers.accept(tokens[-1], user=actor)
        assert (replacement.pk, replacement.status, replacement.member_id, replacement.created_at) == (
            active.pk, "registered", actor.pk, active.created_at)
    else:
        space.enabled_features = sorted(set(space.enabled_features) | {
            "events.orders", "events.seat_holds", "events.ticket_types", "charges.enabled", "charges.events",
        })
        space.save(update_fields=["enabled_features"])
        ticket = create_ticket(event, actor=actor, name="Replacement ticket", amount=Decimal("10"))
        purchase = place(actor, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
        assert (purchase.status_code, purchase.data.get("code")) == (201, None)
        order = EventOrder.objects.get(event=event, buyer=actor)
        payment = order_payment(order)
        assert (order.status, payment.amount) == ("pending", Decimal("10.00"))
        settle_offline(payment, actor)
        order.refresh_from_db()
        replacement = order.seats.get().registration
        assert (order.status, replacement.status, replacement.member_id) == ("paid", "registered", actor.pk)
        assert replacement.pk != active.pk and replacement.created_at > offer.decided_at

    assignment.refresh_from_db()
    response.refresh_from_db()
    assert (assignment.registration_id, assignment.state, response.state) == (active.pk, "open", "draft")
    fresh = request(world, command.prepared.url, values=envelope(form.version))
    created = fresh.send()
    assert (created.status_code, created.data.get("code"), created.data) == (201, None, {
        "id": assignment.pk, "version": assignment.version + 1, "state": "open",
        "response_id": response.pk, "response_version": response.version + 1,
    })
    assignment.refresh_from_db()
    response.refresh_from_db()
    assert (assignment.registration_id, assignment.owner_member_id, response.state, response.answers_snapshot) == (
        replacement.pk, actor.pk, "draft", "{}")
    reopened = AuditLog.objects.get(makerspace=space, action="event.stage_form.reopened",
        target_type=assignment._meta.label_lower, target_id=str(assignment.pk))
    assert (reopened.meta["reason_code"], reopened.meta["assignment_version"]) == (
        "participation_resumed", assignment.version)
    fresh_receipt = EventCommandReceipt.objects.get(event=event, actor=actor, operation_uuid=fresh.body["operation_id"])
    assert fresh_receipt.response_reference == _bound_draft(created.data, assignment)

    before = fresh.effects()
    retry = fresh.send()
    assert (retry.status_code, retry.data.get("code"), retry.content) == (201, None, created.content)
    unchanged(before)
    for retry in (command, changed):
        before = retry.effects()
        refused = retry.send()
        assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
        assert "response_id" not in refused.data
        unchanged(before)
    receipt.refresh_from_db()
    assert receipt.response_reference == original_reference
    if transfer_back:
        return

    recipient_world = world_for(space, recipient, event=event, stage_form=form)
    recipient_command = request(recipient_world, command.prepared.url, values=command.body)
    assert recipient_command.body == command.body
    # The recipient's first signed-in request of the day records their browser session, once; no other row may change.
    days, day = WebSessionActivityDay.objects.filter(user=recipient), "accounts.WebSessionActivityDay"
    assert not days.exists()
    for first_request in (True, False):
        before = recipient_command.effects()
        refused = recipient_command.send()
        assert (refused.status_code, refused.data.get("code")) == (409, "stage_not_applicable")
        assert "response_id" not in refused.data
        assert not EventCommandReceipt.objects.filter(event=event, actor=recipient,
            operation_uuid=command.body["operation_id"]).exists()
        if first_request:
            assert days.count() == 1 and recipient_command.effects()[day][0] == before[day][0] + 1
            before[day] = recipient_command.effects()[day]
        unchanged(before)

    old_response = request(recipient_world, reverse("member-event-stage-response", kwargs={
        "makerspace_id": space.pk, "pk": event.pk, "response_id": first.data["response_id"]}), method="GET")
    before = old_response.effects()
    refused = old_response.send()
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before)


def test_fresh_stage_draft_key_cannot_open_a_cancelled_assignment(replay_world):
    from apps.events.staged_forms.assignment_workflow import manage

    staged(replay_world)
    form, assignment, response = (replay_world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    cancelled = manage(event_id=form.event_id, actor=replay_world.actor, assignment_id=assignment.pk, action="cancel",
        data=envelope(assignment.version, expected_stage_form_version=form.version,
                      expected_response_version=response.version, confirmed=True,
                      reason_code="no_longer_required", reason="Stage no longer required."))
    form.refresh_from_db()
    response.refresh_from_db()
    assert (form.state, cancelled["state"], response.state) == ("published", "cancelled", "withdrawn")
    command = request(replay_world, reverse("member-event-stage-draft", kwargs={
        "makerspace_id": replay_world.space.pk, "pk": form.event_id, "stage_form_id": form.pk}),
        values=envelope(form.version))
    receipts = EventCommandReceipt.objects.filter(event_id=form.event_id, operation_uuid=command.body["operation_id"])
    audits = AuditLog.objects.filter(makerspace=replay_world.space, action="event.stage_form.draft_created",
                                    target_id=str(assignment.pk))
    assert not receipts.exists() and not audits.exists()
    missing_url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": replay_world.space.pk, "pk": form.event_id, "stage_form_id": form.pk + 90_000})
    missing_form = replace(command, prepared=replace(command.prepared, url=missing_url))
    # Observe the route's HTTP counter before comparing domain effects.
    absent = missing_form.send()
    assert (absent.status_code, absent.data.get("code")) == (404, "not_found")
    before = command.effects()
    missing = missing_form.send()
    assert (missing.status_code, missing.data.get("code"), missing.content) == (
        404, "not_found", absent.content)
    unchanged(before)
    for attempt in (command, command, command.changed({"expected_version": form.version + 1})):
        before = command.effects()
        refused = attempt.send()
        assert (refused.status_code, refused.data.get("code"), refused.content) == (404, "not_found", missing.content)
        assert "response_id" not in refused.data
        assert not receipts.exists() and not audits.exists()
        unchanged(before)


def test_stage_draft_conceals_cancelled_registration_before_stage_reconciliation(replay_world):
    from apps.events.services_registration import register
    from apps.events.services_registration_state import cancel_registration
    from tests.events.checkin_helpers import make_event

    actor = replay_world.actor
    event = make_event(replay_world.space, title="Cancelled draft registration", cancellation_cutoff_hours=0)
    registration = register(event, member=actor, actor=actor)
    assert registration.status == "registered"
    world = replace(replay_world, objects={**replay_world.objects, "event": event})
    command, changed, first = _draft(world, "browser")
    form, assignment, response = (world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    assert (assignment.registration_id, assignment.application_id) == (registration.pk, None)
    original_reference = _bound_draft(first.data, assignment)

    cancelled = cancel_registration(registration, actor=actor, member_cancel=True)
    assert cancelled.status == "cancelled"
    assignment.refresh_from_db()
    response.refresh_from_db()
    assert (assignment.state, response.state) == ("open", "draft")

    missing_url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": world.space.pk, "pk": event.pk, "stage_form_id": form.pk + 90_000})
    before = command.effects()
    missing = replace(command, prepared=replace(command.prepared, url=missing_url)).send()
    assert (missing.status_code, missing.data.get("code")) == (404, "not_found")
    unchanged(before)
    fresh = request(world, command.prepared.url, values=envelope(form.version))
    virtual = request(world, command.prepared.url, values=envelope(form.version, creation_operation_id=str(uuid4())))
    fresh.telemetry = command.telemetry
    virtual.telemetry = command.telemetry
    for attempt in (command, changed, fresh, virtual):
        before = attempt.effects()
        refused = attempt.send()
        assert (refused.status_code, refused.data.get("code"), refused.content) == (404, "not_found", missing.content)
        unchanged(before)
    assert not EventCommandReceipt.objects.filter(event=event, operation_uuid__in=[
        fresh.body["operation_id"], virtual.body["operation_id"],
    ]).exists()
    receipt = EventCommandReceipt.objects.get(event=event, operation_uuid=command.body["operation_id"])
    assert receipt.response_reference == original_reference


def test_fresh_rsvp_stage_draft_waits_for_reregistration_promotion(replay_world):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.services_registration import register
    from apps.events.services_registration_state import cancel_registration
    from apps.events.staged_forms.response_models import StageFormAssignment
    from tests.events.checkin_helpers import make_event, make_member
    from tests.events.staged_forms.conftest import definition

    actor, space = replay_world.actor, replay_world.space
    event = make_event(space, title="Waitlisted draft registration", capacity=1, cancellation_cutoff_hours=0)
    form = definition(SimpleNamespace(event=event, now=timezone.now()), stage="accepted_rsvp", activation_point="rsvp")
    original = register(event, member=actor, actor=actor)
    assert original.status == "registered"
    world = replace(replay_world, objects={**replay_world.objects, "event": event, "stage_form": form})
    url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": space.pk, "pk": event.pk, "stage_form_id": form.pk})
    initial = request(world, url, values=envelope(form.version))
    first = initial.send()
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (201, None, "open")
    assignment = StageFormAssignment.objects.get(pk=first.data["id"])
    generation = original.created_at
    assert assignment.registration_id == original.pk

    assert cancel_registration(original, actor=actor, member_cancel=True).status == "cancelled"
    peer = make_member(space, "stage-spot-holder")
    occupying = register(event, member=peer, actor=peer)
    waitlisted = register(event, member=actor, actor=actor)
    assert (occupying.status, waitlisted.pk, waitlisted.status, waitlisted.created_at > generation) == (
        "registered", original.pk, "waitlisted", True)
    assignment.refresh_from_db()
    assert (assignment.version, assignment.state, assignment.response.state) == (
        first.data["version"], "open", "draft")

    blocked = request(world, url, values=envelope(form.version))
    blocked.telemetry = initial.telemetry
    for command in (initial, blocked):
        before = command.effects()
        refused = command.send()
        assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
        assert "response_id" not in refused.data
        unchanged(before)

    assert cancel_registration(occupying, actor=peer, member_cancel=True).status == "cancelled"
    waitlisted.refresh_from_db()
    assert waitlisted.status == "registered"
    fresh = request(world, url, values=envelope(form.version))
    created = fresh.send()
    assert (created.status_code, created.data.get("code"), created.data) == (201, None, {
        "id": assignment.pk, "version": first.data["version"] + 1, "state": "open",
        "response_id": first.data["response_id"], "response_version": first.data["response_version"] + 1,
    })
    assignment.refresh_from_db()
    assert assignment.registration_id == waitlisted.pk
    reopened = AuditLog.objects.get(makerspace=space, target_type=assignment._meta.label_lower,
        target_id=str(assignment.pk), action="event.stage_form.reopened")
    assert reopened.meta["reason_code"] == "participation_resumed"


def test_stage_draft_replay_rejects_a_reused_registration_before_and_after_reopening(replay_world):
    from apps.events.services_registration import register
    from apps.events.services_registration_state import cancel_registration
    from tests.events.checkin_helpers import make_event

    actor = replay_world.actor
    event = make_event(replay_world.space, title="Reused draft registration", cancellation_cutoff_hours=0)
    original = register(event, member=actor, actor=actor)
    world = replace(replay_world, objects={**replay_world.objects, "event": event})
    command, _changed, first = _draft(world, "browser")
    form, assignment, response = (world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    assert (form.required, assignment.registration_id, first.data.get("code")) == (False, original.pk, None)
    generation = original.created_at

    assert cancel_registration(original, actor=actor, member_cancel=True).status == "cancelled"
    resumed = register(event, member=actor, actor=actor)
    assert (resumed.pk, resumed.status, resumed.created_at > generation) == (original.pk, "registered", True)
    assignment.refresh_from_db()
    response.refresh_from_db()
    assert (assignment.state, assignment.version, response.state) == ("open", first.data["version"], "draft")
    before = command.effects()
    refused = command.send()
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before)

    fresh = request(world, command.prepared.url, values=envelope(form.version))
    created = fresh.send()
    assert (created.status_code, created.data.get("code"), created.data) == (201, None, {
        "id": assignment.pk, "version": assignment.version + 1, "state": "open",
        "response_id": response.pk, "response_version": response.version + 1,
    })
    before = command.effects()
    refused = command.send()
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before)
    before = fresh.effects()
    retry = fresh.send()
    assert (retry.status_code, retry.data.get("code"), retry.content) == (201, None, created.content)
    unchanged(before)


def test_virtual_stage_draft_replays_after_the_original_inline_signup(replay_world):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.contracts.form_operations import child_form_operation_id
    from apps.events.models import EventRegistration
    from apps.events.services_registration import register
    from apps.events.services_registration_state import cancel_registration
    from apps.events.staged_forms.response_models import StageFormAssignment
    from tests.events.checkin_helpers import make_event
    from tests.events.staged_forms.conftest import definition, payload

    actor, space = replay_world.actor, replay_world.space
    event = make_event(space, title="Signup with a virtual stage draft", registration_audience="accounts",
                       cancellation_cutoff_hours=0)
    form = definition(SimpleNamespace(event=event, now=timezone.now()))
    world = replace(replay_world, objects={**replay_world.objects, "event": event, "stage_form": form})
    outer = uuid4()
    command = request(world, reverse("member-event-stage-draft", kwargs={
        "makerspace_id": space.pk, "pk": event.pk, "stage_form_id": form.pk}),
        values=envelope(form.version, creation_operation_id=str(outer)))
    first = command.send()
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (201, None, "open")
    assignment = StageFormAssignment.objects.get(stage_form=form, owner_member=actor)
    creation_id = child_form_operation_id(outer, event_id=event.pk, owner_id=actor.pk, slot=f"stage:{form.pk}")
    assert (assignment.pk, assignment.registration_id, assignment.creation_operation_id) == (
        first.data["id"], None, creation_id)

    omitted = request(world, command.prepared.url, values=envelope(form.version,
        operation_id=command.body["operation_id"]))
    assert "creation_operation_id" not in omitted.body
    omitted.telemetry = command.telemetry
    before = omitted.effects()
    conflict = omitted.send()
    assert (conflict.status_code, conflict.data.get("code")) == (409, "idempotency_conflict")
    unchanged(before)

    signup = request(world, reverse("public-event-register", kwargs={
        "makerspace_slug": space.slug, "public_token": event.public_token}),
        values={"operation_id": str(outer), "stage_forms": [payload(form)]}).send()
    registration = EventRegistration.objects.get(event=event, member=actor)
    assert (signup.status_code, signup.data.get("code"), signup.data["registration_id"]) == (201, None, registration.pk)
    assignment.refresh_from_db()
    assert (assignment.registration_id, assignment.creation_operation_id, assignment.state) == (
        registration.pk, creation_id, "completed")

    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data.get("code"), retry.content) == (201, None, first.content)
    unchanged(before)

    before = command.effects()
    conflict = command.changed({"creation_operation_id": str(uuid4())}).send()
    assert (conflict.status_code, conflict.data.get("code")) == (409, "idempotency_conflict")
    unchanged(before)

    generation = registration.created_at
    assert cancel_registration(registration, actor=actor, member_cancel=True).status == "cancelled"
    resumed = register(event, member=actor, actor=actor)
    assert (resumed.pk, resumed.status, resumed.created_at > generation) == (registration.pk, "registered", True)
    assignment.refresh_from_db()
    assert (assignment.registration_id, assignment.creation_operation_id) == (registration.pk, creation_id)
    before = command.effects()
    refused = command.send()
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before)


def test_post_signup_draft_retry_rechecks_membership_after_preflight(replay_world, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from django.db import connection, transaction
    from django.utils import timezone

    from apps.events.staged_forms import transactions
    from apps.makerspaces.models import MakerspaceMembership
    from tests.events.checkin_helpers import make_event
    from tests.events.staged_forms.conftest import definition, payload

    space, actor = replay_world.space, replay_world.actor
    membership = MakerspaceMembership.objects.get(makerspace=space, user=actor, status="active")
    event = make_event(space, registration_audience="accounts")
    form = definition(SimpleNamespace(event=event, now=timezone.now()))
    world = replace(replay_world, objects={**replay_world.objects, "event": event, "stage_form": form})
    url = reverse("member-event-stage-draft", args=[space.pk, event.pk, form.pk])
    signup_key = str(uuid4())
    original = request(world, url, values=envelope(form.version, creation_operation_id=signup_key))
    opened = original.send()
    assert (opened.status_code, opened.data.get("code"), opened.data["state"]) == (201, None, "open")
    signup = request(world, reverse("public-event-register", args=[space.slug, event.public_token]),
                     values={"operation_id": signup_key, "stage_forms": [payload(form)]}).send()
    assert (signup.status_code, signup.data.get("code"), signup.data["status"]) == (201, None, "registered")
    fresh = request(world, url, values=envelope(form.version))
    fresh.telemetry = original.telemetry
    original_fences = transactions.fences
    snapshots = []

    def revoke():
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '2s'")
                return MakerspaceMembership.objects.filter(pk=membership.pk).update(status="revoked")
        finally:
            connection.close()

    @contextmanager
    def revoke_before_locks(**scope):
        with ThreadPoolExecutor(max_workers=1) as executor:
            assert executor.submit(revoke).result(timeout=5) == 1
        snapshots.append(original.effects())
        with original_fences(**scope):
            yield

    with monkeypatch.context() as scoped:
        scoped.setattr(transactions, "fences", revoke_before_locks)
        refused = original.send()
    assert (refused.status_code, refused.data.get("code")) == (403, "account_restricted")
    assert len(snapshots) == 1
    unchanged(snapshots[0])
    before = fresh.effects()
    fresh_refusal = fresh.send()
    assert (fresh_refusal.status_code, fresh_refusal.data) == (403, refused.data)
    unchanged(before)


@pytest.mark.parametrize("path", ["withdraw", "staff-remove", "decline", "expire", "demote"])
def test_stage_draft_generation_follows_the_application_through_interruption_and_readmission(canonical_world, path):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.hackathons.admission_decisions import finish_batch, stage
    from apps.events.hackathons.admission_maintenance import expire_due, promote_waiters
    from apps.events.hackathons.admission_rsvp import rsvp, withdraw
    from apps.events.hackathons.admission_workflow import save_application
    from apps.events.services_registration_state import cancel_registration
    from tests.census.adapters.d02_replay import world_for
    from tests.events.programme.integration.g2a_support import apply, command
    from tests.events.staged_forms.conftest import definition

    w = canonical_world
    event, actor = w.event, w.owner
    event.payment_amount = 0
    event.save(update_fields=["payment_amount"])
    confirmed = path in {"withdraw", "staff-remove"}
    form = definition(SimpleNamespace(event=event, now=timezone.now()), stage="accepted_rsvp",
                      activation_point="rsvp" if confirmed else "accepted")
    app = apply(w)
    if confirmed:
        rsvp(event_id=event.pk, actor=actor, data=command(app.version, decision="accept"))
        app.refresh_from_db()
    assert app.state == ("confirmed" if confirmed else "offered")
    registration = app.registration
    world = world_for(w.space, actor, event=event, stage_form=form)
    url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": w.space.pk, "pk": event.pk, "stage_form_id": form.pk})
    original = request(world, url, values=envelope(form.version))
    first = original.send()
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (201, None, "open")
    first_receipt = EventCommandReceipt.objects.get(event=event, operation_uuid=original.body["operation_id"])
    first_generation = first_receipt.response_reference["_participation"]["generation"]

    if path == "withdraw":
        withdraw(event_id=event.pk, actor=actor, data=command(app.version, reason_code="participant_withdrew"))
    elif path == "staff-remove":
        cancel_registration(registration, actor=w.manager)
    elif path == "expire":
        type(app).objects.filter(pk=app.pk).update(rsvp_due_at=timezone.now())
        assert expire_due(event_id=event.pk) == 1
    else:
        rsvp(event_id=event.pk, actor=actor, data=command(app.version,
            decision="waitlist" if path == "demote" else "decline"))
    app.refresh_from_db()
    assert app.state == {"withdraw": "withdrawn", "staff-remove": "withdrawn", "decline": "declined",
                         "expire": "expired", "demote": "waitlisted"}[path]
    _assert_draft_generation_hidden(world, original, form)

    if path == "demote":
        promote_waiters(event_id=event.pk, actor=w.manager, data=command(w.config.version))
    else:
        w.config.review_mode = "rolling"
        w.config.save(update_fields=["review_mode"])
        form_data = {"form": {"schema_version": 2, "form_id": "application", "revision": 1},
                     "answers": {}, "event_date_revision": event.event_date_revision}
        app, status = save_application(event=event, actor=actor, payload=command(app.version, **form_data), submit=False)
        assert (status, app.state, app.registration_id) == (200, "draft", registration.pk)
        _assert_draft_generation_hidden(world, original, form)
        app, status = save_application(event=event, actor=actor, submit=True, payload=command(
            app.version, coc={"revision": 1, "accepted": True}, **form_data))
        assert (status, app.state, app.registration_id, app.registration.status, app.registration.created_at) == (
            200, "submitted", registration.pk, "pending_approval", registration.created_at)
        # All of these requests precede any stage reconciliation.
        assert form.assignments.get().version == first.data["version"]
        _assert_draft_generation_hidden(world, original, form)
        w.config.review_mode = "auto"
        w.config.save(update_fields=["review_mode"])
        batch = stage(event_id=event.pk, actor=w.manager, data=command(0, decisions=[{
            "application_id": app.pk, "expected_version": app.version, "outcome": "offer", "reason_code": "readmit",
        }]))
        finish_batch(event_id=event.pk, actor=w.manager, data=command(batch.version, batch_id=batch.pk))
    app.refresh_from_db()
    assert (app.state, app.registration_id) == ("offered", registration.pk)
    if confirmed:
        _assert_draft_generation_hidden(world, original, form)
        rsvp(event_id=event.pk, actor=actor, data=command(app.version, decision="accept"))

    fresh = request(world, url, values=envelope(form.version))
    reopened = fresh.send()
    assert (reopened.status_code, reopened.data.get("code"), reopened.data) == (201, None, {
        "id": first.data["id"], "version": first.data["version"] + 1, "state": "open",
        "response_id": first.data["response_id"], "response_version": first.data["response_version"] + 1,
    })
    new_receipt = EventCommandReceipt.objects.get(event=event, operation_uuid=fresh.body["operation_id"])
    assert new_receipt.response_reference["_participation"]["generation"] > first_generation
    before = fresh.effects()
    retry = fresh.send()
    assert (retry.status_code, retry.data.get("code"), retry.data, retry.content) == (
        201, None, reopened.data, reopened.content)
    unchanged(before)
    before = original.effects()
    refused = original.send()
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before)


@pytest.mark.parametrize("review_mode", ["auto", "rolling"])
@pytest.mark.parametrize("save_first", [False, True], ids=["direct-submit", "application-saved"])
def test_virtual_stage_draft_binds_to_one_inline_application_submit(canonical_world, review_mode, save_first):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.hackathons.admission_rsvp import withdraw
    from apps.events.hackathons.admission_workflow import save_application
    from tests.census.adapters.d02_replay import world_for
    from tests.events.collab_helpers import make_member
    from tests.events.programme.integration.g2a_support import command
    from tests.events.staged_forms.conftest import definition, payload

    w = canonical_world
    make_member(w.space, user=w.owner)
    w.config.review_mode = review_mode
    w.config.save(update_fields=["review_mode"])
    form = definition(SimpleNamespace(event=w.event, now=timezone.now()))
    world = world_for(w.space, w.owner, event=w.event, stage_form=form)
    url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": w.space.pk, "pk": w.event.pk, "stage_form_id": form.pk})
    fields = {"form": {"schema_version": 2, "form_id": "application", "revision": 1}, "answers": {},
              "event_date_revision": w.event.event_date_revision}
    signup = command(0, **fields, coc={"revision": 1, "accepted": True},
        stage_forms=[payload(form)])
    original = request(world, url, values=envelope(form.version, creation_operation_id=str(signup["operation_id"])))
    created = original.send()
    assert (created.status_code, created.data.get("code"), created.data["state"]) == (201, None, "open")
    if save_first:
        app, status = save_application(event=w.event, actor=w.owner, payload=command(0, **fields), submit=False)
        assert (status, app.state, app.registration_id) == (201, "draft", None)
        assert AuditLog.objects.filter(action="event.hackathon.application_saved", target_id=str(app.pk),
                                       makerspace=w.space, actor=w.owner).exists()
        before = original.effects()
        replayed = original.send()
        assert (replayed.status_code, replayed.data.get("code"), replayed.content) == (201, None, created.content)
        unchanged(before)
        fresh = request(world, url, values=envelope(form.version))
        current = fresh.send()
        assert (current.status_code, current.data.get("code"), current.content) == (201, None, created.content)
        signup["expected_version"] = app.version
    app, status = save_application(event=w.event, actor=w.owner, payload=signup, submit=True)
    assert (status, app.state) == (200 if save_first else 201, "offered" if review_mode == "auto" else "submitted")
    assignment = form.assignments.get()
    assert (assignment.application_id, assignment.registration_id, assignment.state) == (
        app.pk, app.registration_id, "completed")
    before = original.effects()
    replayed = original.send()
    assert (replayed.status_code, replayed.data.get("code"), replayed.content) == (201, None, created.content)
    unchanged(before)
    before = original.effects()
    conflict = original.changed({"creation_operation_id": str(uuid4())}).send()
    assert (conflict.status_code, conflict.data.get("code")) == (409, "idempotency_conflict")
    unchanged(before)
    withdraw(event_id=w.event.pk, actor=w.owner, data=command(app.version, reason_code="participant_withdrew"))
    _assert_draft_generation_hidden(world, original, form)


def test_virtual_stage_draft_linked_to_an_unsubmitted_application_rechecks_signup(canonical_world):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.hackathons.admission_workflow import save_application
    from tests.census.adapters.d02_replay import world_for
    from tests.events.programme.integration.g2a_support import command
    from tests.events.staged_forms.conftest import definition

    w = canonical_world
    app, status = save_application(event=w.event, actor=w.owner, submit=False, payload=command(0,
        form={"schema_version": 2, "form_id": "application", "revision": 1}, answers={},
        event_date_revision=w.event.event_date_revision))
    assert (status, app.state, app.submitted_at, app.registration_id) == (201, "draft", None, None)
    form = definition(SimpleNamespace(event=w.event, now=timezone.now()), required=False)
    world = world_for(w.space, w.owner, event=w.event, stage_form=form)
    url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": w.space.pk, "pk": w.event.pk, "stage_form_id": form.pk})
    original = request(world, url, values=envelope(form.version, creation_operation_id=str(uuid4())))
    opened = original.send()
    assert (opened.status_code, opened.data.get("code"), opened.data["state"]) == (201, None, "open")
    assignment = form.assignments.get(pk=opened.data["id"])
    assert (assignment.application_id, assignment.registration_id) == (app.pk, None)
    assert assignment.creation_operation_id is not None

    changed = replace(original, prepared=replace(original.prepared, body={
        key: value for key, value in original.body.items() if key != "creation_operation_id"
    }))
    other_form = definition(SimpleNamespace(event=w.event, now=timezone.now()), key="second-stage", required=False)
    other_url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": w.space.pk, "pk": w.event.pk, "stage_form_id": other_form.pk})
    other = replace(changed, prepared=replace(changed.prepared, url=other_url))
    before = other.effects()
    conflict = other.send()
    # A draft's creation key belongs to its stage form; reusing it on another form is an operation conflict.
    assert (conflict.status_code, conflict.data.get("code")) == (409, "operation_conflict")
    unchanged(before)

    w.config.application_closes_at = timezone.now()
    w.config.save(update_fields=["application_closes_at"])
    refusals = []
    for attempt in (original, changed, other):
        before = attempt.effects()
        refused = attempt.send()
        assert (refused.status_code, refused.data.get("code")) == (409, "applications_closed")
        unchanged(before)
        refusals.append(refused.content)
    assert refusals[0] == refusals[1] == refusals[2]


@contextmanager
def _hold_deadline_worker_locks(monkeypatch, assignment):
    from threading import Event

    from django.db import connection, connections

    from apps.events.staged_forms import stage_workflow, tasks
    from tests.support.concurrency import _BoundedThreadPoolExecutor

    locked, release = Event(), Event()
    reconcile_deadlines = stage_workflow.reconcile_deadlines_locked

    def pause_after_lock(*, event, now, locks, owner_ids=None):
        reconcile_deadlines(event=event, now=assignment.effective_due_at, locks=locks, owner_ids=owner_ids)
        locked.set()
        assert release.wait(20)

    def worker():
        try:
            return tasks.reconcile_event(assignment.event_id)
        finally:
            connections.close_all()

    monkeypatch.setattr(stage_workflow, "reconcile_deadlines_locked", pause_after_lock)
    with _BoundedThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(worker)
        try:
            assert locked.wait(10), "Deadline worker did not reach its locked transaction"
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '2s'")
            yield
        finally:
            release.set()
            with connection.cursor() as cursor:
                cursor.execute("RESET lock_timeout")
        assert pending.result(timeout=10) == 1


@pytest.mark.parametrize("first_draft_request", ["replay", "fresh", "deadline-worker", "unrelated-signup"])
def test_optional_virtual_draft_follows_its_application_signup(canonical_world, first_draft_request, monkeypatch):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.accounts.channel_usage import flush_local_buffer
    from apps.events.hackathons.admission_workflow import save_application
    from tests.census.adapters.d02_replay import world_for
    from tests.events.collab_helpers import make_member
    from tests.events.programme.integration.g2a_support import command
    from tests.events.staged_forms.conftest import definition, payload

    w = canonical_world
    make_member(w.space, user=w.owner)
    w.config.review_mode = "rolling"
    w.config.save(update_fields=["review_mode"])
    form = definition(SimpleNamespace(event=w.event, now=timezone.now()), required=False)
    world = world_for(w.space, w.owner, event=w.event, stage_form=form)
    base = {"makerspace_id": w.space.pk, "pk": w.event.pk}
    url = reverse("member-event-stage-draft", kwargs={**base, "stage_form_id": form.pk})
    fields = {"form": {"schema_version": 2, "form_id": "application", "revision": 1}, "answers": {},
              "event_date_revision": w.event.event_date_revision}
    signup = command(0, **fields, coc={"revision": 1, "accepted": True})
    creation = {"creation_operation_id": str(signup["operation_id"])}
    original = request(world, url, values=envelope(form.version, **creation))
    opened = original.send()
    assert (opened.status_code, opened.data.get("code"), opened.data["state"]) == (201, None, "open")

    response_url = reverse("member-event-stage-response", kwargs={**base, "response_id": opened.data["response_id"]})
    draft = payload(form, answers={"answer": "Keep my draft"}, operation_id=str(uuid4()),
        expected_version=opened.data["response_version"], expected_assignment_version=opened.data["version"])
    draft.pop("stage_form_id")
    client = world.clients["browser"]
    saved = client.put(response_url, draft, format="json", HTTP_IDEMPOTENCY_KEY=draft["operation_id"])
    assert (saved.status_code, saved.data.get("code"), saved.data["state"]) == (200, None, "draft")
    flush_local_buffer()

    if first_draft_request == "unrelated-signup":
        # A prior save with the matching operation is insufficient to prove submission.
        saved_app, saved_status = save_application(event=w.event, actor=w.owner,
            payload=command(0, **fields, operation_id=signup["operation_id"]), submit=False)
        assert (saved_status, saved_app.state, saved_app.registration_id) == (201, "draft", None)
        signup.update(operation_id=uuid4(), expected_version=saved_app.version)
    app, status = save_application(event=w.event, actor=w.owner, payload=signup, submit=True)
    assert (status, app.state, app.registration_id is not None) == (
        200 if first_draft_request == "unrelated-signup" else 201, "submitted", True)
    assignment = form.assignments.get()
    if first_draft_request == "unrelated-signup":
        _assert_draft_generation_hidden(world, original, form)
        assignment.refresh_from_db()
        assert (assignment.application_id, assignment.registration_id) == (None, None)
        return

    assert (assignment.pk, assignment.application_id, assignment.registration_id, assignment.state) == (
        opened.data["id"], app.pk, app.registration_id, "open")
    bindings = AuditLog.objects.filter(makerspace=w.space, actor=w.owner, action="event.stage_form.draft_bound",
        target_type="events.stageformassignment", target_id=str(assignment.pk))
    assert bindings.count() == 1
    assert not assignment.response.submitted_revisions.exists()

    fresh = request(world, url, values=envelope(form.version))
    fresh.telemetry = original.telemetry
    expected_fresh = {**opened.data, "version": assignment.version, "response_version": saved.data["version"]}
    attempts = (fresh, original) if first_draft_request == "fresh" else (original, fresh)
    worker_locks = (_hold_deadline_worker_locks(monkeypatch, assignment)
                    if first_draft_request == "deadline-worker" else nullcontext())
    if first_draft_request == "deadline-worker":
        # A retry waits for the worker's space lock instead of answering from data that is about to change, and
        # is told to try again when the wait runs out; the two replays after the worker are checked below.
        with worker_locks:
            before = original.effects()
            busy = original.send()
            assert (busy.status_code, busy.data.get("code")) == (503, "busy")
            unchanged(before)
        attempts = ()
    for attempt in attempts:
        before = attempt.effects()
        ack = attempt.send()
        assert (ack.status_code, ack.data.get("code")) == (201, None)
        if attempt is original:
            assert ack.content == opened.content
        else:
            assert ack.data == expected_fresh
        unchanged(before)

    assignment.refresh_from_db()
    if first_draft_request == "deadline-worker":
        assert (assignment.state, assignment.response.state) == ("overdue", "locked")
    before = original.effects()
    replayed = original.send()
    assert (replayed.status_code, replayed.data.get("code"), replayed.content) == (201, None, opened.content)
    unchanged(before)
    before = fresh.effects()
    current_ack = fresh.send()
    assert (current_ack.status_code, current_ack.data.get("code"), current_ack.data) == (201, None, {
        **expected_fresh, "version": assignment.version, "state": assignment.state,
        "response_version": assignment.response.version,
    })
    unchanged(before)
    current = client.get(response_url)
    assert (current.status_code, current.data.get("code"), current.data["state"], current.data["version"]) == (
        200, None, assignment.response.state, assignment.response.version)
    assert [answer["value"] for answer in current.data["answers"]["answers"]] == ["Keep my draft"]


@pytest.mark.parametrize(("assignment_state", "response_state", "linked"), [
    ("completed", "submitted", True),
    ("completed", "draft", False),
    ("open", "submitted", False),
    ("open", "locked", True),
])
def test_first_draft_post_after_inline_signup_reads_the_existing_response(
    replay_world, monkeypatch, assignment_state, response_state, linked,
):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.staged_forms import views_member
    from tests.events.checkin_helpers import make_event
    from tests.events.staged_forms.conftest import definition, payload

    space, actor = replay_world.space, replay_world.actor
    event = make_event(space, registration_audience="accounts")
    form = definition(SimpleNamespace(event=event, now=timezone.now()))
    world = replace(replay_world, objects={**replay_world.objects, "event": event, "stage_form": form})
    signup_key = str(uuid4())
    signup = request(world, reverse("public-event-register", args=[space.slug, event.public_token]),
                     values={"operation_id": signup_key, "stage_forms": [payload(form)]}).send()
    assert (signup.status_code, signup.data.get("code"), signup.data["status"]) == (201, None, "registered")
    assignment = form.assignments.get(owner_member=actor, registration_id=signup.data["registration_id"])
    response = assignment.response
    assert (assignment.state, response.state, response.current_submitted_revision_id) == (
        "completed", "submitted", response.submitted_revisions.get().pk)
    receipts = EventCommandReceipt.objects.filter(event=event, actor=actor)
    assert [str(key) for key in receipts.values_list("operation_uuid", flat=True)] == [signup_key]

    if (assignment_state, response_state, linked) != ("completed", "submitted", True):
        # Each signal independently covers rows with incomplete historical state.
        type(assignment).objects.filter(pk=assignment.pk).update(
            state=assignment_state, creation_operation_id=None, completed_response=None)
        type(response).objects.filter(pk=response.pk).update(state=response_state,
            current_submitted_revision_id=response.current_submitted_revision_id if linked else None)

    base = {"makerspace_id": space.pk, "pk": event.pk}
    listing = request(world, reverse("member-event-stage-form-list", kwargs=base), method="GET")
    listed = listing.send()
    assert (listed.status_code, listed.data.get("code")) == (200, None)
    url = reverse("member-event-stage-draft", kwargs={**base, "stage_form_id": form.pk})
    expected = {"id": assignment.pk, "version": assignment.version, "state": assignment_state,
                "response_id": response.pk, "response_version": response.version}

    def prohibit_command(*args, **kwargs):
        pytest.fail("A post-signup draft read must stay out of the write command")

    with monkeypatch.context() as scoped:
        scoped.setattr(views_member, "command", prohibit_command)
        fresh = request(world, url, values=envelope(form.version))
        fresh.telemetry = listing.telemetry
        before = fresh.effects()
        current = fresh.send()
        assert (current.status_code, current.data.get("code"), current.data) == (201, None, expected)
        unchanged(before)

    # Exercise the locked recheck when the initial read misses and the key belongs to signup.
    monkeypatch.setattr(views_member, "read_signup_draft", lambda *args, **kwargs: None)
    reused = request(world, url, values=envelope(form.version, operation_id=signup_key))
    reused.telemetry = listing.telemetry
    before = reused.effects()
    current = reused.send()
    if (assignment_state, response_state, linked) == ("completed", "submitted", True):
        assert (current.status_code, current.data.get("code"), current.data) == (201, None, expected)
    else:
        assert (current.status_code, current.data.get("code")) == (409, "operation_conflict")
    unchanged(before)


def test_inline_signup_draft_key_conflicts_on_a_different_form(replay_world, monkeypatch):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.staged_forms import views_member
    from tests.events.checkin_helpers import make_event
    from tests.events.staged_forms.conftest import definition, payload

    space, actor = replay_world.space, replay_world.actor
    event = make_event(space, registration_audience="accounts")
    env = SimpleNamespace(event=event, now=timezone.now())
    first_form = definition(env, key="first")
    second_form = definition(env, key="second")
    base = {"makerspace_id": space.pk, "pk": event.pk}
    signup_key = str(uuid4())
    creation = {"creation_operation_id": signup_key}
    drafts = []
    for form in (first_form, second_form):
        world = replace(replay_world, objects={**replay_world.objects, "event": event, "stage_form": form})
        url = reverse("member-event-stage-draft", kwargs={**base, "stage_form_id": form.pk})
        draft = request(world, url, values=envelope(form.version, **creation))
        opened = draft.send()
        assert (opened.status_code, opened.data.get("code"), opened.data["state"]) == (201, None, "open")
        drafts.append((draft, opened.data["response_id"]))

    signup = request(world, reverse("public-event-register", args=[space.slug, event.public_token]),
                     values={"operation_id": signup_key, "stage_forms": [payload(first_form), payload(second_form)]}).send()
    assert (signup.status_code, signup.data.get("code"), signup.data["status"]) == (201, None, "registered")
    for form, (_, response_id) in zip((first_form, second_form), drafts, strict=True):
        assignment = form.assignments.get(owner_member=actor)
        assert (assignment.state, assignment.response.state, assignment.response.pk) == ("completed", "submitted", response_id)

    first_key = drafts[0][0].body["operation_id"]
    wrong_form = request(world, url, values=envelope(second_form.version, operation_id=first_key, **creation))
    for locked_recheck in (False, True):
        with monkeypatch.context() as scoped:
            if locked_recheck:
                scoped.setattr(views_member, "read_signup_draft", lambda *args, **kwargs: None)
            before = wrong_form.effects()
            refused = wrong_form.send()
            assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
            assert "response_id" not in refused.data
            unchanged(before)


def test_completed_rsvp_draft_validates_version_then_rejects_creation_operation(replay_world, monkeypatch):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.services_registration import register
    from apps.events.staged_forms import views_member
    from tests.events.checkin_helpers import make_event
    from tests.events.staged_forms.conftest import definition, payload

    space, actor = replay_world.space, replay_world.actor
    event = make_event(space, registration_audience="accounts")
    form = definition(SimpleNamespace(event=event, now=timezone.now()), stage="accepted_rsvp", activation_point="rsvp")
    registration = register(event, member=actor, actor=actor)
    assert registration.status == "registered"
    world = replace(replay_world, objects={**replay_world.objects, "event": event, "stage_form": form})
    base = {"makerspace_id": space.pk, "pk": event.pk}
    url = reverse("member-event-stage-draft", kwargs={**base, "stage_form_id": form.pk})
    opened = request(world, url, values=envelope(form.version)).send()
    assert (opened.status_code, opened.data.get("code"), opened.data["state"]) == (201, None, "open")
    submit_url = reverse("member-event-stage-response-submit", kwargs={**base, "response_id": opened.data["response_id"]})
    body = payload(form, **envelope(opened.data["response_version"], expected_assignment_version=opened.data["version"]))
    body.pop("stage_form_id")
    submitted = request(world, submit_url, values=body).send()
    assert (submitted.status_code, submitted.data.get("code"), submitted.data["state"]) == (200, None, "submitted")
    assert form.assignments.get(owner_member=actor).state == "completed"

    wrong_stage = request(world, url, values=envelope(form.version, creation_operation_id=str(uuid4())))
    stale = wrong_stage.changed({"expected_version": form.version + 1})
    submit_key_retry = request(world, url, values=envelope(form.version + 1, operation_id=body["operation_id"]))
    for locked_recheck in (False, True):
        with monkeypatch.context() as scoped:
            if locked_recheck:
                scoped.setattr(views_member, "read_signup_draft", lambda *args, **kwargs: None)
            for attempt, code in ((submit_key_retry, "idempotency_conflict"), (stale, "stale_version"),
                                  (wrong_stage, "stage_not_inline")):
                before = attempt.effects()
                refused = attempt.send()
                assert (refused.status_code, refused.data.get("code")) == (409, code)
                unchanged(before)


def test_application_save_key_cannot_acknowledge_the_inline_stage_draft(canonical_world):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.hackathons.admission_workflow import save_application
    from tests.census.adapters.d02_replay import world_for
    from tests.events.collab_helpers import make_member
    from tests.events.programme.integration.g2a_support import command
    from tests.events.staged_forms.conftest import definition, payload

    w = canonical_world
    make_member(w.space, user=w.owner)
    w.config.review_mode = "rolling"
    w.config.save(update_fields=["review_mode"])
    form = definition(SimpleNamespace(event=w.event, now=timezone.now()))
    world = world_for(w.space, w.owner, event=w.event, stage_form=form)
    fields = {"form": {"schema_version": 2, "form_id": "application", "revision": 1},
              "answers": {}, "event_date_revision": w.event.event_date_revision}
    save = command(0, **fields)
    draft, status = save_application(event=w.event, actor=w.owner, payload=save)
    assert (status, draft.state, draft.registration_id) == (201, "draft", None)
    submit = command(draft.version, **fields, coc={"revision": 1, "accepted": True}, stage_forms=[payload(form)])
    application, status = save_application(event=w.event, actor=w.owner, payload=submit, submit=True)
    assert (status, application.state, application.pk) == (200, "submitted", draft.pk)
    assignment = form.assignments.get(owner_member=w.owner, application=application)
    assert (assignment.state, assignment.response.state) == ("completed", "submitted")

    url = reverse("member-event-stage-draft", args=[w.space.pk, w.event.pk, form.pk])
    submitted_key = request(world, url, values=envelope(form.version, operation_id=str(submit["operation_id"])))
    current = submitted_key.send()
    assert (current.status_code, current.data.get("code"), current.data["response_id"]) == (
        201, None, assignment.response.pk)
    save_key = request(world, url, values=envelope(form.version, operation_id=str(save["operation_id"])))
    save_key.telemetry = submitted_key.telemetry
    before = save_key.effects()
    refused = save_key.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
    assert "response_id" not in refused.data
    unchanged(before)


@pytest.mark.parametrize(("signup_path", "has_signup_receipt"), [
    ("registration", False),
    ("staff-self-registration", True),
    ("public-self-registration", False),
    ("public-self-registration", True),
    ("collaborative-self-registration", False),
    ("application", True),
    ("saved-application", True),
])
def test_legacy_inline_signup_draft_acknowledgements_are_read_only(
    canonical_world, monkeypatch, signup_path, has_signup_receipt,
):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events import services_registration_receipts
    from apps.events.hackathons.admission_workflow import save_application
    from apps.events.services_registration import register
    from apps.events.staged_forms import inline_submission, views_member
    from apps.events.staged_forms.transactions import Context
    from tests.census.adapters.d02_replay import world_for
    from tests.events.checkin_helpers import make_event
    from tests.events.collab_helpers import make_member
    from tests.events.programme.integration.g2a_support import command
    from tests.events.staged_forms.conftest import definition, payload

    w = canonical_world
    hackathon = signup_path in {"application", "saved-application"}
    staff = signup_path == "staff-self-registration"
    collaborative = signup_path == "collaborative-self-registration"
    actor = w.manager if staff else w.owner
    if not staff:
        make_member(w.space, user=actor)
    event = w.event if hackathon else make_event(w.space, registration_audience="accounts")
    form = definition(SimpleNamespace(event=event, now=timezone.now()))
    world = world_for(w.space, actor, event=event, stage_form=form)
    url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": w.space.pk, "pk": event.pk, "stage_form_id": form.pk})
    operation_id = uuid4()
    original = request(world, url, values=envelope(form.version, creation_operation_id=str(operation_id)))
    finish = Context.finish

    def finish_legacy(ctx, row, *, bind_draft=False, **extra):
        return finish(ctx, row, **extra)

    with monkeypatch.context() as scoped:
        scoped.setattr(Context, "finish", finish_legacy)
        opened = original.send()
    assert (opened.status_code, opened.data.get("code"), opened.data["state"]) == (201, None, "open")
    receipts = EventCommandReceipt.objects.filter(event=event, actor=actor)
    draft_receipt = receipts.get(operation_uuid=original.body["operation_id"])
    assert draft_receipt.response_reference == opened.data

    # HEAD bound submitted inline drafts without emitting a draft_bound audit.
    stages = {"stage_forms": [payload(form)]}
    with monkeypatch.context() as scoped:
        scoped.setattr(inline_submission, "record", lambda *args, **kwargs: None)
        if hackathon:
            w.config.review_mode = "rolling"
            w.config.save(update_fields=["review_mode"])
            fields = {"form": {"schema_version": 2, "form_id": "application", "revision": 1},
                      "answers": {}, "event_date_revision": event.event_date_revision}
            version, submitted_status = 0, 201
            if signup_path == "saved-application":
                draft, draft_status = save_application(event=event, actor=actor, payload=command(0, **fields))
                assert (draft_status, draft.state, draft.registration_id) == (201, "draft", None)
                version, submitted_status = draft.version, 200
            application, status = save_application(event=event, actor=actor, submit=True, payload=command(
                version, operation_id=operation_id, coc={"revision": 1, "accepted": True}, **fields, **stages))
            assert (status, application.state) == (submitted_status, "submitted")
            registration_id, application_id = application.registration_id, application.pk
        elif signup_path == "registration" or staff:
            registration = register(event, member=actor, actor=actor, staff_registration=staff, phone="1234567890",
                                    operation_id=operation_id, inline_forms=stages)
            assert registration.status == "registered"
            registration_id, application_id = registration.pk, None
        else:
            if not has_signup_receipt:
                # HEAD accepted the operation for binding and skipped the self-registration receipt.
                scoped.setattr(services_registration_receipts, "operation_id", lambda *args: None)
            signup_url = (reverse("member-collaborative-event-register", args=[w.space.pk, event.pk]) if collaborative
                          else reverse("public-event-register", args=[w.space.slug, event.public_token]))
            registered = request(world, signup_url, values={"operation_id": str(operation_id), **stages}).send()
            assert (registered.status_code, registered.data.get("code"), registered.data["status"]) == (201, None, "registered")
            registration_id, application_id = registered.data["registration_id"], None

    signup_receipt = receipts.filter(operation_uuid=operation_id).first()
    if has_signup_receipt:
        assert signup_receipt is not None
    else:
        assert signup_receipt is None
    assignment = form.assignments.get(owner_member=actor)
    response = assignment.response
    assert (assignment.pk, assignment.registration_id, assignment.application_id, assignment.state, response.pk) == (
        opened.data["id"], registration_id, application_id, "completed", opened.data["response_id"])
    submitted = response.submitted_revisions.get()
    assert (submitted.revision, submitted.submitted_by_id, response.current_submitted_revision_id) == (
        1, actor.pk, submitted.pk)
    if hackathon:
        reference = signup_receipt.response_reference
        stage_operation = reference["inline"]["form_operations"][f"stage:{form.pk}"]
        assert (reference["kind"], reference["id"], stage_operation["subject_id"], stage_operation["operation_id"]) == (
            "application", application_id, response.pk, str(assignment.creation_operation_id))
    else:
        created = AuditLog.objects.get(makerspace=w.space, actor=actor, action="event.registration_created",
            target_type="events.eventregistration", target_id=str(registration_id))
        assert draft_receipt.created_at < assignment.registration.created_at <= submitted.submitted_at <= created.created_at
    assert not AuditLog.objects.filter(makerspace=w.space, action="event.stage_form.draft_bound",
        target_type="events.stageformassignment", target_id=str(assignment.pk)).exists()

    def prohibit_command(*args, **kwargs):
        pytest.fail("A legacy post-signup draft read must not enter the write command")

    monkeypatch.setattr(views_member, "command", prohibit_command)
    fresh = request(world, url, values=envelope(form.version))
    fresh.telemetry = original.telemetry
    before = fresh.effects()
    current = fresh.send()
    assert (current.status_code, current.data.get("code"), current.data) == (201, None, {
        **opened.data, "state": "completed", "version": assignment.version, "response_version": response.version,
    })
    unchanged(before)
    before = original.effects()
    retry = original.send()
    assert (retry.status_code, retry.data.get("code"), retry.content) == (201, None, opened.content)
    unchanged(before)


def test_ordinary_registration_binds_an_omitted_optional_virtual_draft(replay_world):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.models import HackathonApplication
    from tests.events.checkin_helpers import make_event
    from tests.events.staged_forms.conftest import definition

    space, actor = replay_world.space, replay_world.actor
    event = make_event(space, title="Ordinary signup with a virtual draft", registration_audience="accounts")
    form = definition(SimpleNamespace(event=event, now=timezone.now()), required=False)
    world = replace(replay_world, objects={**replay_world.objects, "event": event, "stage_form": form})
    url = reverse("member-event-stage-draft", kwargs={"makerspace_id": space.pk, "pk": event.pk, "stage_form_id": form.pk})
    operation = str(uuid4())
    original = request(world, url, values=envelope(form.version, creation_operation_id=operation))
    opened = original.send()
    assert (opened.status_code, opened.data.get("code"), opened.data["state"]) == (201, None, "open")
    signup = request(world, reverse("public-event-register", kwargs={
        "makerspace_slug": space.slug, "public_token": event.public_token}), values={"operation_id": operation}).send()
    assert (signup.status_code, signup.data.get("code"), signup.data["status"]) == (201, None, "registered")
    assignment = form.assignments.get(owner_member=actor)
    assert (assignment.pk, assignment.registration_id, assignment.application_id, assignment.response.pk) == (
        opened.data["id"], signup.data["registration_id"], None, opened.data["response_id"])
    assert not HackathonApplication.objects.filter(event=event, member=actor).exists()
    assert AuditLog.objects.filter(makerspace=space, actor=actor, action="event.stage_form.draft_bound",
        target_type="events.stageformassignment", target_id=str(assignment.pk), meta__response_id=opened.data["response_id"]).count() == 1

    fresh = request(world, url, values=envelope(form.version))
    fresh.telemetry = original.telemetry
    signup_retry = request(world, url, values=envelope(form.version, operation_id=operation, creation_operation_id=operation))
    for attempt in (original, fresh, signup_retry):
        before = attempt.effects()
        ack = attempt.send()
        assert (ack.status_code, ack.data.get("code"), ack.content) == (201, None, opened.content)
        unchanged(before)


def test_ordinary_signup_key_cannot_acknowledge_a_separately_submitted_form(replay_world):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.contracts.form_operations import child_form_operation_id
    from tests.events.checkin_helpers import make_event
    from tests.events.staged_forms.conftest import definition, payload

    space, actor = replay_world.space, replay_world.actor
    event = make_event(space, registration_audience="accounts")
    form = definition(SimpleNamespace(event=event, now=timezone.now()), required=False)
    world = replace(replay_world, objects={**replay_world.objects, "event": event, "stage_form": form})
    signup_key = uuid4()
    signup = request(world, reverse("public-event-register", args=[space.slug, event.public_token]),
                     values={"operation_id": str(signup_key)}).send()
    assert (signup.status_code, signup.data.get("code"), signup.data["status"]) == (201, None, "registered")
    assert not form.assignments.filter(owner_member=actor).exists()

    base = {"makerspace_id": space.pk, "pk": event.pk}
    url = reverse("member-event-stage-draft", kwargs={**base, "stage_form_id": form.pk})
    later = request(world, url, values=envelope(form.version, creation_operation_id=str(signup_key)))
    opened = later.send()
    assert (opened.status_code, opened.data.get("code"), opened.data["state"]) == (201, None, "open")
    submit_url = reverse("member-event-stage-response-submit", kwargs={**base, "response_id": opened.data["response_id"]})
    body = payload(form, **envelope(opened.data["response_version"], expected_assignment_version=opened.data["version"]))
    body.pop("stage_form_id")
    submitted = request(world, submit_url, values=body).send()
    assert (submitted.status_code, submitted.data.get("code"), submitted.data["state"]) == (200, None, "submitted")
    assignment = form.assignments.get(owner_member=actor)
    assert (assignment.registration_id, assignment.creation_operation_id, assignment.response.pk) == (
        signup.data["registration_id"], child_form_operation_id(signup_key, event_id=event.pk, owner_id=actor.pk,
            slot=f"stage:{form.pk}"), opened.data["response_id"])

    for key in (signup_key, uuid4()):
        reused = request(world, url, values=envelope(form.version, operation_id=str(key), creation_operation_id=str(signup_key)))
        before = reused.effects()
        refused = reused.send()
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
        assert "response_id" not in refused.data
        unchanged(before)


def test_fresh_stage_draft_reopens_an_optional_form_after_reregistration(replay_world):
    from apps.events.services_registration import register
    from apps.events.services_registration_state import cancel_registration
    from apps.events.staged_forms.tasks import reconcile_event
    from tests.events.checkin_helpers import make_event

    actor = replay_world.actor
    event = make_event(replay_world.space, title="Optional form re-registration", cancellation_cutoff_hours=0)
    first_registration = register(event, member=actor, actor=actor)
    assert first_registration.status == "registered"
    world = replace(replay_world, objects={**replay_world.objects, "event": event})
    staged(world)
    form, assignment, response = (world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    assert (form.state, form.required, assignment.state, response.state) == ("published", False, "open", "draft")

    cancelled = cancel_registration(first_registration, actor=actor, member_cancel=True)
    assert cancelled.status == "cancelled"
    # Finish the previous sweep, then process the owner on the next page cycle.
    reconcile_event(event.pk)
    reconcile_event(event.pk)
    assignment.refresh_from_db()
    response.refresh_from_db()
    assert (assignment.state, assignment.cancellation_reason_code, response.state) == (
        "cancelled", "participation_cancelled", "withdrawn")
    resumed = register(event, member=actor, actor=actor)
    assert resumed.status == "registered" and resumed.created_at > assignment.cancelled_at
    assignment.refresh_from_db()
    assert assignment.state == "cancelled"  # No stage worker has run since registration resumed.

    command = request(world, reverse("member-event-stage-draft", kwargs={
        "makerspace_id": world.space.pk, "pk": event.pk, "stage_form_id": form.pk}),
        values=envelope(form.version))
    first = command.send()
    assert (first.status_code, first.data.get("code"), first.data) == (201, None, {
        "id": assignment.pk, "version": assignment.version + 1, "state": "open",
        "response_id": response.pk, "response_version": response.version + 1,
    })
    assignment.refresh_from_db()
    response.refresh_from_db()
    assert (assignment.registration_id, assignment.cancelled_at, response.state) == (resumed.pk, None, "draft")
    assert AuditLog.objects.filter(action="event.stage_form.reopened", makerspace=world.space,
        target_type=assignment._meta.label_lower, target_id=str(assignment.pk),
        meta__reason_code="participation_resumed").count() == 1
    receipt = EventCommandReceipt.objects.get(event=event, operation_uuid=command.body["operation_id"])
    assert receipt.response_reference == _bound_draft(first.data, assignment)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data.get("code"), retry.data) == (201, None, first.data)
    unchanged(before)


@pytest.mark.parametrize("staff_cancelled_assignment", [False, True], ids=["participant-cancelled", "staff-cancelled"])
def test_fresh_stage_draft_checks_replacement_registration_before_reconciliation(replay_world, staff_cancelled_assignment):
    from decimal import Decimal

    from apps.events.services_registration import register
    from apps.events.services_registration_state import cancel_registration
    from apps.events.staged_forms.assignment_workflow import manage
    from tests.events.checkin_helpers import make_event

    actor = replay_world.actor
    event = make_event(replay_world.space, title="Optional form with a replacement registration",
                       cancellation_cutoff_hours=0, payment_amount=Decimal("10"))
    original = register(event, member=actor, actor=actor)
    assert original.status == "registered"
    world = replace(replay_world, objects={**replay_world.objects, "event": event})
    staged(world)
    form, assignment, response = (world.objects[key] for key in ("stage_form", "stage_assignment", "response"))
    assert (form.required, assignment.registration_id, assignment.state, response.state) == (
        False, original.pk, "open", "draft")
    if staff_cancelled_assignment:
        result = manage(event_id=event.pk, actor=actor, assignment_id=assignment.pk, action="cancel",
            data=envelope(assignment.version, expected_stage_form_version=form.version,
                          expected_response_version=response.version, confirmed=True,
                          reason_code="participation_cancelled", reason="Staff closed this assignment."))
        assert result["state"] == "cancelled"

    cancelled = cancel_registration(original, actor=actor, member_cancel=True)
    resumed = register(event, member=actor, actor=actor)
    assert (cancelled.status, resumed.status, resumed.pk != original.pk) == ("cancelled", "registered", True)
    assert resumed.created_at > cancelled.cancelled_at
    assignment.refresh_from_db()
    response.refresh_from_db()
    assert assignment.registration_id == original.pk
    command = request(world, reverse("member-event-stage-draft", kwargs={
        "makerspace_id": world.space.pk, "pk": event.pk, "stage_form_id": form.pk}), values=envelope(form.version))
    audits = AuditLog.objects.filter(action="event.stage_form.reopened", makerspace=world.space,
                                    target_type=assignment._meta.label_lower, target_id=str(assignment.pk))
    receipt = EventCommandReceipt.objects.filter(event=event, operation_uuid=command.body["operation_id"])
    if staff_cancelled_assignment:
        assert (assignment.state, assignment.cancelled_by_id, response.state) == ("cancelled", actor.pk, "withdrawn")
        # The first signed-in request of the day also records the browser session; no other row may change.
        before = command.effects()
        refused = command.send()
        assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
        after = command.effects()
        day = "accounts.WebSessionActivityDay"
        assert {key: row for key, row in after.items() if key != day} == {
            key: row for key, row in before.items() if key != day}
        before = command.effects()
        again = command.send()
        assert (again.status_code, again.data.get("code")) == (404, "not_found")
        assert not receipt.exists() and not audits.exists()
        unchanged(before)
        return

    assert (assignment.state, response.state) == ("open", "draft")
    first = command.send()
    assert (first.status_code, first.data.get("code"), first.data) == (201, None, {
        "id": assignment.pk, "version": assignment.version + 1, "state": "open",
        "response_id": response.pk, "response_version": response.version + 1,
    })
    assignment.refresh_from_db()
    response.refresh_from_db()
    assert (assignment.registration_id, assignment.cancelled_at, response.state) == (resumed.pk, None, "draft")
    assert audits.get().meta["reason_code"] == "participation_resumed"
    assert receipt.get().response_reference == _bound_draft(first.data, assignment)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data.get("code"), retry.content) == (201, None, first.content)
    unchanged(before)


@pytest.mark.parametrize("path", ["restore", "staff-readd", "crew-readd", "reaccept", "payment-lapse"])
def test_stage_draft_generation_follows_registration_interruption_and_reuse(replay_world, path):
    from decimal import Decimal

    from django.utils import timezone

    from apps.events import pay_window
    from apps.events.contributions import crew_workflow
    from apps.events.services_registration import register
    from apps.events.services_registration_state import cancel_registration, reaccept_registration, reject_registration
    from apps.events.services_registration_tools import restore_registration
    from tests.events.checkin_helpers import make_event

    actor, space = replay_world.actor, replay_world.space
    features = {
        "crew-readd": {"events.crew"},
        "payment-lapse": {"events.pay_window", "charges.enabled", "charges.events"},
    }.get(path, set())
    if features:
        space.enabled_features = sorted({*space.enabled_features, *features})
        space.save(update_fields=["enabled_features"])
    event = make_event(space, registration_requires_approval=path == "reaccept", cancellation_cutoff_hours=0,
                       payment_amount=Decimal("10") if path == "payment-lapse" else Decimal("0"))
    if path == "crew-readd":
        crew = crew_workflow.add(event, actor=actor, member=actor)
        original = crew.registration
    else:
        original = register(event, member=actor, actor=actor)
    world = replace(replay_world, objects={**replay_world.objects, "event": event})
    command, _, first = _draft(world, "browser")
    form = world.objects["stage_form"]

    if path == "crew-readd":
        crew_workflow.end(event, actor=actor, crew_id=crew.pk, own=False)
    elif path == "reaccept":
        assert reject_registration(original, actor=actor).status == "rejected"
    elif path == "payment-lapse":
        type(original).objects.filter(pk=original.pk).update(pay_by=timezone.now())
        assert pay_window.expire(original.pk) is True
    else:
        assert cancel_registration(original, actor=actor).status == "cancelled"
    _assert_draft_generation_hidden(world, command, form)
    interrupted = AuditLog.objects.get(makerspace=space, target_type=original._meta.label_lower,
        target_id=str(original.pk), action="event.registration_rejected" if path == "reaccept" else "event.registration_cancelled")

    if path == "restore":
        resumed = restore_registration(original, actor=actor)
    elif path == "staff-readd":
        resumed = register(event, member=actor, actor=actor, staff_registration=True)
    elif path == "crew-readd":
        resumed = crew_workflow.add(event, actor=actor, member=actor).registration
    else:
        resumed = (reaccept_registration(original, actor=actor) if path == "reaccept"
                   else register(event, member=actor, actor=actor))
    assert (resumed.pk == original.pk, resumed.status) == (path != "payment-lapse", "registered")
    if path not in {"staff-readd", "payment-lapse"}:
        assert resumed.created_at == original.created_at

    before = command.effects()
    refused = command.send()
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before)
    fresh = request(world, command.prepared.url, values=envelope(form.version))
    reopened = fresh.send()
    assert (reopened.status_code, reopened.data.get("code"), reopened.data) == (201, None, {
        "id": first.data["id"], "version": first.data["version"] + 1, "state": "open",
        "response_id": first.data["response_id"], "response_version": first.data["response_version"] + 1,
    })
    receipt = EventCommandReceipt.objects.get(event=event, actor=actor, operation_uuid=fresh.body["operation_id"])
    assert receipt.response_reference["_participation"]["generation"] == interrupted.pk
    before = fresh.effects()
    retry = fresh.send()
    assert (retry.status_code, retry.data.get("code"), retry.content) == (201, None, reopened.content)
    unchanged(before)


@pytest.mark.parametrize("path", ["staff-reopen", "roster-invalidated"])
def test_stage_draft_generation_follows_cohort_revision(canonical_world, path):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.hackathons.admission_cohorts import invalidate_locked, reopen_locked
    from apps.events.hackathons.admission_transactions import command as admission_command
    from apps.events.hackathons.admission_workflow import save_application
    from tests.census.adapters.d02_replay import world_for
    from tests.events.programme.integration.g2a_support import command
    from tests.events.programme.integration.test_g2a_cohort_lifecycle import cohort
    from tests.events.staged_forms.conftest import definition

    w = canonical_world
    w.config.review_mode = "rolling"
    w.config.save(update_fields=["review_mode"])
    form = definition(SimpleNamespace(event=w.event, now=timezone.now()))
    team, app, _ = cohort(w)
    cohort_id = app.cohort_id
    registration_id = app.registration_id
    assert app.state == "submitted"
    world = world_for(w.space, w.owner, event=w.event, stage_form=form)
    url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": w.space.pk, "pk": w.event.pk, "stage_form_id": form.pk})
    original = request(world, url, values=envelope(form.version))
    first = original.send()
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (201, None, "open")

    with admission_command(event_id=w.event.pk, actor=w.manager, data=command(app.version),
                           action="test.cohort_revision", permission="review_applications") as ctx:
        if path == "staff-reopen":
            reopen_locked(ctx, app.cohort)
        else:
            invalidate_locked(ctx, team)
        ctx.finish("cohort", cohort_id)
    app.refresh_from_db()
    assert (app.state, app.registration_id, app.submitted_at is not None) == ("draft", registration_id, True)
    _assert_draft_generation_hidden(world, original, form)

    app, status = save_application(event=w.event, actor=w.owner, submit=True, payload=command(
        app.version, form={"schema_version": 2, "form_id": "application", "revision": 1}, answers={},
        event_date_revision=w.event.event_date_revision, coc={"revision": 1, "accepted": True}))
    assert (status, app.state, app.registration_id) == (200, "submitted", registration_id)
    fresh = request(world, url, values=envelope(form.version))
    reopened = fresh.send()
    assert (reopened.status_code, reopened.data.get("code"), reopened.data) == (201, None, {
        "id": first.data["id"], "version": first.data["version"] + 1, "state": "open",
        "response_id": first.data["response_id"], "response_version": first.data["response_version"] + 1,
    })
    before = original.effects()
    refused = original.send()
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before)


@pytest.mark.parametrize("path", ["approval", "check-in", "attendance-correction"])
def test_stage_draft_receipt_replays_through_an_uninterrupted_registration_lifecycle(replay_world, path):
    from apps.events import services
    from tests.events.checkin_helpers import make_event

    actor = replay_world.actor
    event = make_event(replay_world.space, registration_requires_approval=path == "approval")
    registration = services.register(event, member=actor, actor=actor)
    if path == "attendance-correction":
        registration = services.mark_attended(registration, actor=actor)
    world = replace(replay_world, objects={**replay_world.objects, "event": event})
    original, _, first = _draft(world, "browser")
    form = world.objects["stage_form"]

    if path == "approval":
        assert services.approve_registration(registration, actor=actor).status == "registered"
    elif path == "check-in":
        assert services.mark_attended(registration, actor=actor).status == "attended"
    else:
        corrected, _ = services.correct_attendance(registration, actor=actor)
        assert corrected.status == "registered"
    before = original.effects()
    replayed = original.send()
    assert (replayed.status_code, replayed.data.get("code"), replayed.content) == (201, None, first.content)
    unchanged(before)
    fresh = request(world, original.prepared.url, values=envelope(form.version))
    current = fresh.send()
    assert (current.status_code, current.data.get("code"), current.content) == (201, None, first.content)
    receipts = EventCommandReceipt.objects.filter(event=event, actor=actor)
    old_generation = receipts.get(operation_uuid=original.body["operation_id"]).response_reference["_participation"]
    new_generation = receipts.get(operation_uuid=fresh.body["operation_id"]).response_reference["_participation"]
    assert new_generation == old_generation


@pytest.mark.parametrize("path", ["release-offer", "initial-waitlist", "promote", "rsvp-confirm", "demote-with-access"])
def test_stage_draft_receipt_replays_through_an_uninterrupted_application_lifecycle(canonical_world, path):
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.hackathons.admission_decisions import finish_batch, stage
    from apps.events.hackathons.admission_maintenance import promote_waiters
    from apps.events.hackathons.admission_rsvp import rsvp
    from tests.census.adapters.d02_replay import world_for
    from tests.events.programme.integration.g2a_support import apply, command
    from tests.events.staged_forms.conftest import definition

    w = canonical_world
    w.event.payment_amount = 0
    w.event.save(update_fields=["payment_amount"])
    first_decision = path in {"release-offer", "initial-waitlist"}
    if first_decision:
        w.config.review_mode = "rolling"
        w.config.save(update_fields=["review_mode"])
    form = definition(SimpleNamespace(event=w.event, now=timezone.now()))
    app = apply(w)
    if path == "promote":
        rsvp(event_id=w.event.pk, actor=w.owner, data=command(app.version, decision="waitlist"))
        app.refresh_from_db()
    assert app.state == ("submitted" if first_decision else "waitlisted" if path == "promote" else "offered")

    world = world_for(w.space, w.owner, event=w.event, stage_form=form)
    url = reverse("member-event-stage-draft", kwargs={
        "makerspace_id": w.space.pk, "pk": w.event.pk, "stage_form_id": form.pk})
    original = request(world, url, values=envelope(form.version))
    first = original.send()
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (201, None, "open")

    if first_decision:
        w.config.review_mode = "auto"
        w.config.save(update_fields=["review_mode"])
        batch = stage(event_id=w.event.pk, actor=w.manager, data=command(0, decisions=[{
            "application_id": app.pk, "expected_version": app.version, "reason_code": "first_decision",
            "outcome": "offer" if path == "release-offer" else "waitlist",
        }]))
        finish_batch(event_id=w.event.pk, actor=w.manager, data=command(batch.version, batch_id=batch.pk))
    elif path == "promote":
        promote_waiters(event_id=w.event.pk, actor=w.manager, data=command(w.config.version))
    else:
        rsvp(event_id=w.event.pk, actor=w.owner, data=command(app.version,
             decision="accept" if path == "rsvp-confirm" else "waitlist"))
    app.refresh_from_db()
    assert app.state == {"release-offer": "offered", "initial-waitlist": "waitlisted", "promote": "offered",
                         "rsvp-confirm": "confirmed", "demote-with-access": "waitlisted"}[path]
    before = original.effects()
    replayed = original.send()
    assert (replayed.status_code, replayed.data.get("code"), replayed.content) == (201, None, first.content)
    unchanged(before)
