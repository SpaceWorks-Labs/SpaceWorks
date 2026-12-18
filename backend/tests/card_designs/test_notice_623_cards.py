"""Decision 623: staff-issued member cards notify exactly like auto-issue; a cancelled card job sends nothing."""
import pytest
from django.test import TestCase

from apps.integrations.models_contract import NotificationEnvelope
from tests.l3_local.helpers import card_space, manager, member

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def _rows(space, event):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event)


def test_a_staff_issued_card_sends_card_issued_to_the_holder_only_once_and_a_refused_issue_adds_none():
    from django.core.exceptions import PermissionDenied
    from apps.makerspaces import member_card_services as services

    space = card_space("n623-issue")
    sm = manager(space)
    holder, holder_membership = member(space, "holder")
    other, _other_membership = member(space, "other")
    with TestCase.captureOnCommitCallbacks(execute=True):
        card = services.issue_card(sm, holder_membership)
    rows = _rows(space, "card_issued")
    assert rows.count() == 1
    row = rows.get()
    assert (row.recipient_id, row.audience, row.source_kind, row.source_id) == (
        holder.pk, "requester", "card_designs.card_notice", str(card.pk))
    assert other.pk not in set(rows.values_list("recipient_id", flat=True))
    with TestCase.captureOnCommitCallbacks(execute=True):
        with pytest.raises(PermissionDenied):
            services.issue_card(sm, holder_membership)  # a live card already exists
    assert _rows(space, "card_issued").count() == 1
    with TestCase.captureOnCommitCallbacks(execute=True):
        with pytest.raises(PermissionDenied):
            services.issue_card(holder, holder_membership)  # no manage_member_cards authority
    assert _rows(space, "card_issued").count() == 1


def test_a_card_job_the_requester_cancelled_sends_no_card_job_finished():
    from apps.card_designs import jobs
    from apps.makerspaces import member_card_services as services

    space = card_space("n623-cancel")
    sm = manager(space)
    card = services.issue_card(sm, member(space, "j0")[1])
    job, _ = jobs.enqueue(sm, space, "zip", scope="member_cards", targets=[card.pk])
    with TestCase.captureOnCommitCallbacks(execute=True):
        jobs.cancel(sm, job)
    job.refresh_from_db()
    assert job.state == "cancelled"
    assert not _rows(space, "card_job_finished").exists()
