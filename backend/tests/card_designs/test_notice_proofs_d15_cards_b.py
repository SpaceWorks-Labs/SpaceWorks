"""D15 notice proofs for cards, part B: design awaiting approval, "photo needs update", card job finished.

Each test drives the real writer (design submit, the staff photo request and the reminder sweep, the job runner)
and asserts the persisted NotificationEnvelope rows: exact recipients, exact count, and none for a refused or replayed
transition.
"""
import pytest
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.integrations.models_contract import NotificationEnvelope
from tests.l3_local.helpers import card_event, card_space, custom_staff, manager, member

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def _rows(space, event):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event)


def test_card_design_pending_reaches_only_the_member_managers_once_and_a_refused_submit_adds_none():
    from apps.card_designs import approval, designs, resolution

    space = card_space("d15-design", features=("events.id_cards",))
    sm = manager(space)
    editor = custom_staff(space, ["event_manager"], "cardeditor")  # holds manage_events only: no members action
    approval.set_level(sm, space, "event", True)
    event = card_event(space)
    design, _ = resolution.get_or_create(space, "event_card", actor=sm, event=event)
    with TestCase.captureOnCommitCallbacks(execute=True):
        approval_row = designs.submit(editor, design)
    rows = _rows(space, "card_design_pending")
    assert rows.count() == 1
    row = rows.get()
    assert row.recipient_id == sm.pk
    assert row.audience == "staff"
    assert row.source_kind == "card_designs.design"
    assert row.source_id == str(approval_row.pk)
    with TestCase.captureOnCommitCallbacks(execute=True):
        with pytest.raises(ValidationError):
            designs.submit(editor, design)  # already waiting for approval
        with pytest.raises(ValidationError):
            designs.submit(sm, design)  # an approver publishes directly instead
    assert _rows(space, "card_design_pending").count() == 1


def test_card_photo_requested_tells_the_holder_once_per_request_and_a_resolved_request_sends_no_reminder():
    from apps.card_designs.models import CardPhotoRequest
    from apps.card_designs.photos import REMINDER_AFTER, request_update, resolve_requests, send_due_reminders
    from apps.makerspaces import member_card_services as services

    space = card_space("d15-photo")
    sm = manager(space)
    holder, holder_membership = member(space, "holder")
    other, other_membership = member(space, "other")
    card = services.issue_card(sm, holder_membership)
    other_card = services.issue_card(sm, other_membership)
    with TestCase.captureOnCommitCallbacks(execute=True):
        request = request_update(sm, "member_card", card, "Blurry")
    rows = _rows(space, "card_photo_requested")
    assert rows.count() == 1
    row = rows.get()
    assert row.recipient_id == holder.pk
    assert row.audience == "requester"
    assert row.source_kind == "card_designs.photo_request"
    assert row.source_id == str(request.pk)
    with TestCase.captureOnCommitCallbacks(execute=True):
        again = request_update(sm, "member_card", card, "Still blurry")  # the open request is reused
    assert again.pk == request.pk
    assert _rows(space, "card_photo_requested").count() == 1
    CardPhotoRequest.objects.filter(pk=request.pk).update(created_at=timezone.now() - REMINDER_AFTER)
    resolve_requests("member_card", card)  # the holder uploaded a photo
    assert send_due_reminders() == 0  # nothing open is due, so no reminder is sent
    assert _rows(space, "card_photo_requested").count() == 1
    assert other.pk not in set(_rows(space, "card_photo_requested").values_list("recipient_id", flat=True))
    assert other_card.pk


def test_card_job_finished_tells_only_the_requester_once_and_a_user_cancel_or_replayed_run_adds_none():
    from apps.card_designs import jobs
    from apps.card_designs.job_runner import run_chunk
    from apps.makerspaces import member_card_services as services

    space = card_space("d15-job")
    sm = manager(space)
    bystander = manager(space, "bystander")
    cards = [services.issue_card(sm, member(space, f"j{index}")[1]) for index in range(2)]
    cancelled, _ = jobs.enqueue(sm, space, "zip", scope="member_cards", targets=[cards[0].pk])
    with TestCase.captureOnCommitCallbacks(execute=True):
        jobs.cancel(sm, cancelled)  # the person's own cancel is not a "finished" event
    assert not _rows(space, "card_job_finished").exists()
    job, _ = jobs.enqueue(sm, space, "bulk_per_person", scope="member_cards", targets=[cards[1].pk])
    space.enabled_modules = [key for key in space.enabled_modules if key != "membership"]
    space.save(update_fields=["enabled_modules"])
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert run_chunk(job.pk) is False  # the governing module is off: the runner cancels and finishes the job
    job.refresh_from_db()
    assert job.state == "cancelled"
    rows = _rows(space, "card_job_finished")
    assert rows.count() == 1
    row = rows.get()
    assert row.recipient_id == sm.pk
    assert row.audience == "requester"
    assert row.source_kind == "card_designs.job"
    assert row.source_id == str(job.pk)
    assert bystander.pk not in set(rows.values_list("recipient_id", flat=True))
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert run_chunk(job.pk) is False  # finished already: nothing is claimed
    assert _rows(space, "card_job_finished").count() == 1


def test_a_withdrawn_approval_request_tells_the_one_who_asked_once():
    from apps.card_designs import approval, designs, resolution

    space = card_space("d15-withdrawn", features=("events.id_cards",))
    sm = manager(space)
    editor = custom_staff(space, ["event_manager"], "cardeditor2")
    approval.set_level(sm, space, "event", True)
    design, _ = resolution.get_or_create(space, "event_card", actor=sm, event=card_event(space))
    with TestCase.captureOnCommitCallbacks(execute=True):
        designs.submit(editor, design)
    design.refresh_from_db()
    with TestCase.captureOnCommitCallbacks(execute=True):
        designs.save(sm, design, design.document, expected_revision=design.revision, force_revision=True)
    row = _rows(space, "card_design_withdrawn").get()
    assert (row.recipient_id, row.audience) == (editor.pk, "requester")
