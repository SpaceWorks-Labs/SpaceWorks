"""D15 (decision 626): hackathon admission notices fire once, to the applicant, on their transition, never on a refusal.

Uses the programme admission `world`; the admission port records every enqueued notice as keyword arguments
(`kind`, `member_id`, `application_id`), so the recipient is the applicant and the count is exact.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events.hackathons.admission_errors import ProgrammeError
from apps.events.hackathons.admission_rsvp import extend_rsvp, rsvp
from apps.events.hackathons.admission_workflow import save_application
from tests.events.programme.admission.test_support import cmd, submitted, world  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]


def kinds(world, kind):
    return [(row["kind"], row["member_id"]) for row in world.notices if row["kind"] == kind]


def application_body(world, *, accepted=True):
    return cmd(0, event_date_revision=world.event.event_date_revision,
        form={"schema_version": 2, "form_id": "application", "revision": 1}, answers={},
        save_choices={}, saved_detail_versions={}, derivations={}, coc={"revision": 1, "accepted": accepted})


def test_submitting_an_application_notifies_the_applicant_once_and_a_refused_or_replayed_submit_none(world):
    body = application_body(world)
    save_application(event=world.event, actor=world.owner, payload=body, submit=True)
    assert kinds(world, "application_submitted") == [("application_submitted", world.owner.pk)]
    save_application(event=world.event, actor=world.owner, payload=body, submit=True)  # same operation: replayed
    assert kinds(world, "application_submitted") == [("application_submitted", world.owner.pk)]
    with pytest.raises(ProgrammeError) as refused:
        save_application(event=world.event, actor=world.other, payload=application_body(world, accepted=False), submit=True)
    assert refused.value.detail["code"] == "coc_required"
    assert kinds(world, "application_submitted") == [("application_submitted", world.owner.pk)]


def test_confirming_an_rsvp_notifies_the_applicant_once_and_a_refused_or_replayed_rsvp_none(world):
    first, second = submitted(world), submitted(world, world.other)
    body = cmd(first.version, decision="accept")
    rsvp(event_id=world.event.pk, actor=world.owner, data=body)
    assert kinds(world, "application_confirmed") == [("application_confirmed", world.owner.pk)]
    rsvp(event_id=world.event.pk, actor=world.owner, data=body)  # same operation: replayed
    assert kinds(world, "application_confirmed") == [("application_confirmed", world.owner.pk)]
    with pytest.raises(ProgrammeError) as full:  # the only seat is taken, so the second accept is refused
        rsvp(event_id=world.event.pk, actor=world.other, data=cmd(second.version, decision="accept"))
    assert full.value.detail["code"] == "capacity_full"
    assert kinds(world, "application_confirmed") == [("application_confirmed", world.owner.pk)]


def test_extending_an_rsvp_deadline_notifies_the_applicant_once_and_a_refused_extension_none(world):
    app = submitted(world)
    with pytest.raises(ProgrammeError) as past:
        extend_rsvp(event_id=world.event.pk, application_id=app.pk, actor=world.other,
            data=cmd(app.version, rsvp_due_at=timezone.now() - timedelta(hours=1), reason_code="staff_extension"))
    assert past.value.detail["code"] == "invalid_deadline"
    assert kinds(world, "rsvp_extended") == []
    body = cmd(app.version, rsvp_due_at=timezone.now() + timedelta(hours=12), reason_code="staff_extension")
    extend_rsvp(event_id=world.event.pk, application_id=app.pk, actor=world.other, data=body)
    assert kinds(world, "rsvp_extended") == [("rsvp_extended", world.owner.pk)]
    extend_rsvp(event_id=world.event.pk, application_id=app.pk, actor=world.other, data=body)  # replayed
    assert kinds(world, "rsvp_extended") == [("rsvp_extended", world.owner.pk)]
