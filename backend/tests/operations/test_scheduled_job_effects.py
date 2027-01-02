"""One due row has one effect when the scheduled task itself runs, not only the function under it."""
from datetime import timedelta

import pytest
from django.utils import timezone


@pytest.mark.django_db(transaction=True)
def test_the_print_cleanup_task_deletes_one_due_file(monkeypatch):
    from apps.events.certificates import print_custody
    from apps.events.certificates.print_models import BadgePrintCleanupReceipt
    from apps.events.tasks_recovery import sweep_print_cleanup_task
    from tests.events.programme.uploads.test_retained_recovery import normal
    from tests.events.ticketing_helpers import event_space

    normal()
    space = event_space("job-effect-print-cleanup")
    due = timezone.now() - timedelta(minutes=1)
    row = BadgePrintCleanupReceipt.objects.create(
        makerspace_id_snapshot=space.pk, event_id_snapshot=999, object_key="events/badge-print/due.pdf",
        size_bytes=0, not_before=due, next_attempt_at=due)
    deleted = []
    monkeypatch.setattr(print_custody.print_storage, "delete", deleted.append)

    assert sweep_print_cleanup_task()["purged_jobs"] == 1

    row.refresh_from_db()
    assert deleted == [row.object_key] and row.released and row.cleaned_at


@pytest.mark.django_db(transaction=True)
def test_the_photo_reminder_task_reminds_one_due_request_once():
    from apps.card_designs.models import CardPhotoRequest
    from apps.card_designs.photos import REMINDER_AFTER, request_update
    from apps.card_designs.tasks import remind_photo_requests
    from apps.makerspaces import member_card_services as services
    from tests.card_designs.test_notice_proofs_d15_cards_b import _rows, card_space, manager, member

    space = card_space("job-effect-photo")
    staff = manager(space)
    holder, membership = member(space, "holder")
    request = request_update(staff, "member_card", services.issue_card(staff, membership), "Blurry")
    CardPhotoRequest.objects.filter(pk=request.pk).update(created_at=timezone.now() - REMINDER_AFTER)
    before = _rows(space, "card_photo_requested").count()

    assert remind_photo_requests() == 1
    assert remind_photo_requests() == 0

    request.refresh_from_db()
    assert request.reminded_at and _rows(space, "card_photo_requested").count() == before + 1


@pytest.mark.django_db(transaction=True)
def test_photo_requests_of_a_read_only_space_do_not_hold_back_an_open_one():
    from apps.card_designs.models import CardPhotoRequest
    from apps.card_designs.photos import REMINDER_AFTER, request_update
    from apps.card_designs.tasks import remind_photo_requests
    from apps.makerspaces import member_card_services as services
    from apps.space_controls.models import SpaceControlState
    from tests.card_designs.test_notice_proofs_d15_cards_b import _rows, card_space, manager, member

    rows = []
    for slug in ("job-effect-photo-closed", "job-effect-photo-open"):
        space = card_space(slug)
        staff = manager(space)
        _, membership = member(space, "holder")
        rows.append((space, request_update(staff, "member_card", services.issue_card(staff, membership), "Blurry")))
    CardPhotoRequest.objects.update(created_at=timezone.now() - REMINDER_AFTER)
    (closed, waiting), (space, request) = rows
    SpaceControlState.objects.update_or_create(
        makerspace=closed, defaults={"read_only_at": timezone.now(), "read_only_source": "manual"})
    before = _rows(space, "card_photo_requested").count()

    assert remind_photo_requests(limit=1) == 1

    waiting.refresh_from_db()
    request.refresh_from_db()
    assert waiting.reminded_at is None and request.reminded_at
    assert _rows(space, "card_photo_requested").count() == before + 1


@pytest.mark.django_db(transaction=True)
def test_the_card_sweep_sends_few_mails_at_a_time_and_none_for_an_ended_event(monkeypatch):
    from django.test import TestCase

    from apps.card_designs import designs, resolution
    from apps.events import id_cards, tasks_id_cards
    from apps.events.models import Event, EventIdCard
    from tests.card_designs.test_notice_proofs_d15_cards_b import _rows, manager
    from tests.l3_local.test_event_cards import _event, _registration

    space, event = _event("job-effect-cards")
    staff = manager(space)
    design, _ = resolution.get_or_create(space, "event_card", actor=staff, event=event)
    designs.publish(staff, design)  # its commit hook mails holders at once, so they register after it
    holder, _ = _registration(space, event, "first")
    _registration(space, event, "second")
    monkeypatch.setattr(tasks_id_cards, "MAILS_PER_PASS", 1)

    tasks_id_cards.reconcile_event_id_cards_task()
    assert EventIdCard.objects.filter(event=event).count() == 2  # staff see every card at once
    assert _rows(space, "event_card_issued").count() == 1
    tasks_id_cards.reconcile_event_id_cards_task()
    assert _rows(space, "event_card_issued").count() == 2

    # A card issued again to the same person is in My cards already.
    card = EventIdCard.objects.get(event=event, person_id=holder.pk)
    id_cards.revoke(staff, card, "Wrong name")
    id_cards.reissue(staff, EventIdCard.objects.get(pk=card.pk))
    assert _rows(space, "event_card_issued").count() == 2

    late, _ = _registration(space, event, "late")
    Event.objects.filter(pk=event.pk).update(starts_at=timezone.now() - timedelta(hours=3),
                                             ends_at=timezone.now() - timedelta(hours=1))
    assert event.pk not in id_cards.reconcile_due()
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert id_cards.reconcile_event(event.pk) == (1, 0)  # "issue now" still issues the card
    assert _rows(space, "event_card_issued").count() == 2  # and mails nobody after the event
