import logging
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.hackathons import admission_transactions
from apps.events.hackathons.admission_errors import ProgrammeError
from apps.events.hackathons.admission_maintenance import (
    expire_due,
    freeze_closed_applications,
    resume_waitlist,
)
from apps.events.hackathons.admission_models import (
    AdmissionWaitlistSweep,
    HackathonApplication,
    HackathonCocRevision,
    HackathonConfig,
)
from apps.events.tasks_programme import sweep_admission_deadlines_task
from tests.events.programme.admission.test_support import submitted, world  # noqa: F401
from tests.events.ticketing_helpers import event_space, open_event


pytestmark = pytest.mark.django_db(transaction=True)


def enable_hackathons(space):
    space.enabled_features += ["events.hackathons"]
    space.save(update_fields=["enabled_features"])


@pytest.fixture
def hackathon_world(world):
    enable_hackathons(world.space)
    return world


def set_rsvp_deadline(application, days):
    application.rsvp_due_at = timezone.now() + timedelta(days=days)
    application.save(update_fields=["rsvp_due_at"])


def set_application_close(config, days):
    config.application_closes_at = None if days is None else timezone.now() + timedelta(days=days)
    config.save(update_fields=["application_closes_at"])


def application_row(application):
    return HackathonApplication.objects.values().get(pk=application.pk)


def test_expire_due_records_rsvp_deadline_once(hackathon_world):
    w = hackathon_world
    offer = submitted(w)
    set_rsvp_deadline(offer, days=-1)
    original_version = offer.version
    expiry_audit = AuditLog.objects.filter(
        makerspace=w.space,
        target_type="events.hackathonapplication",
        target_id=str(offer.pk),
        action="event.hackathon.application_expired",
    )

    assert expire_due(event_id=w.event.pk) == 1

    expired = application_row(offer)
    assert expired["state"] == "expired"
    assert expired["version"] == original_version + 1
    assert expired["response_at"] is not None
    assert w.bridge.calls == [(offer.registration_id, "cancel")]
    assert w.notices == [{
        "event_id": w.event.pk,
        "member_id": offer.member_id,
        "application_id": offer.pk,
        "revision": original_version + 1,
        "kind": "application_expired",
    }]
    assert list(expiry_audit.values_list("meta", flat=True)) == [{
        "old_state": "offered",
        "new_state": "expired",
        "reason_code": "rsvp_deadline",
    }]

    assert expire_due(event_id=w.event.pk) == 0
    assert application_row(offer) == expired
    assert expiry_audit.count() == 1
    assert len(w.bridge.calls) == len(w.notices) == 1


def test_expire_due_leaves_future_offer_untouched(hackathon_world):
    w = hackathon_world
    offer = submitted(w)
    set_rsvp_deadline(offer, days=1)
    before = application_row(offer)

    assert expire_due(event_id=w.event.pk) == 0

    after = application_row(offer)
    assert after["state"] == "offered"
    assert after == before
    assert w.bridge.calls == w.notices == []


@pytest.mark.parametrize("state", ["submitted", "waitlisted", "confirmed", "declined"])
def test_expire_due_ignores_past_deadline_outside_offered_state(hackathon_world, state):
    w = hackathon_world
    application = submitted(w, state=state)
    set_rsvp_deadline(application, days=-1)
    # Fill the only offer slot so a waitlisted row cannot be promoted by this sweep.
    w.config.offer_capacity = 1
    w.config.save(update_fields=["offer_capacity"])
    live_offer = submitted(w, member=w.other)
    set_rsvp_deadline(live_offer, days=1)
    before = application_row(application)

    assert expire_due(event_id=w.event.pk) == 0

    after = application_row(application)
    assert after["state"] == state
    assert after == before
    assert w.bridge.calls == w.notices == []


@pytest.mark.parametrize("close_in_days", [1, None], ids=["future", "unset"])
def test_freeze_closed_applications_leaves_answers_open_before_close(hackathon_world, close_in_days):
    w = hackathon_world
    application = submitted(w, state="submitted")
    set_application_close(w.config, days=close_in_days)
    before = application_row(application)

    assert freeze_closed_applications(event_id=w.event.pk) == 0

    after = application_row(application)
    assert after["state"] == "submitted"
    assert after["answer_locked_at"] is None
    assert after == before
    assert w.bridge.calls == w.notices == []


@pytest.mark.parametrize("other_state", ["offered", "waitlisted", "declined"])
def test_freeze_closed_applications_locks_only_submitted_answers_once(hackathon_world, other_state):
    w = hackathon_world
    application = submitted(w, state="submitted")
    other = submitted(w, member=w.other, state=other_state)
    set_application_close(w.config, days=-1)
    other_before = application_row(other)

    assert application.answer_locked_at is None
    assert freeze_closed_applications(event_id=w.event.pk) == 1

    locked = application_row(application)
    assert locked["state"] == "submitted"
    assert locked["answer_locked_at"] is not None
    assert locked["version"] == application.version + 1
    assert other_before["answer_locked_at"] is None

    assert freeze_closed_applications(event_id=w.event.pk) == 0
    assert application_row(application) == locked
    other_after = application_row(other)
    assert other_after["state"] == other_state
    assert other_after == other_before
    assert w.bridge.calls == w.notices == []


@pytest.mark.parametrize("service", [expire_due, freeze_closed_applications, resume_waitlist])
def test_maintenance_refuses_disabled_admission_without_writing(hackathon_world, monkeypatch, service):
    w = hackathon_world
    offer = submitted(w)
    set_rsvp_deadline(offer, days=-1)
    application = submitted(w, member=w.other, state="submitted")
    set_application_close(w.config, days=-1)
    offer_before = application_row(offer)
    application_before = application_row(application)
    audit = AuditLog.objects.filter(makerspace=w.space, action__startswith="event.hackathon.")
    audit_count = audit.count()
    monkeypatch.setattr(admission_transactions, "feature_enabled", lambda *_: False)

    with pytest.raises(ProgrammeError) as exc:
        service(event_id=w.event.pk)

    assert exc.value.status_code == 404
    assert exc.value.detail["code"] == "not_found"
    offer_after = application_row(offer)
    assert offer_after["state"] == "offered"
    assert offer_after == offer_before
    application_after = application_row(application)
    assert application_after["state"] == "submitted"
    assert application_after["answer_locked_at"] is None
    assert application_after == application_before
    registration = offer.registration
    registration.refresh_from_db(fields=["status"])
    assert registration.status == "pending_approval"
    assert AdmissionWaitlistSweep.objects.filter(event=w.event).count() == 0
    assert audit.count() == audit_count
    assert w.bridge.calls == w.notices == []


def test_admission_sweep_task_expires_due_offer_without_logging_failure(hackathon_world, caplog):
    w = hackathon_world
    offer = submitted(w)
    set_rsvp_deadline(offer, days=-1 / 1440)  # just now: an offer nobody swept for longer is renewed first (2316)

    with caplog.at_level(logging.ERROR, logger="apps.events.tasks_programme"):
        processed = sweep_admission_deadlines_task()

    assert [
        record for record in caplog.records
        if record.name == "apps.events.tasks_programme"
        and record.getMessage() == "programme admission sweep failed"
    ] == []
    assert processed == 1
    after = application_row(offer)
    assert after["state"] == "expired"
    assert after["version"] == offer.version + 1
    assert w.bridge.calls == [(offer.registration_id, "cancel")]
    assert len(w.notices) == 1


def test_expire_due_limits_expiry_to_the_addressed_event_and_space(hackathon_world):
    w = hackathon_world
    foreign_space = event_space("programme-a-other-space")
    enable_hackathons(foreign_space)
    foreign_event = open_event(foreign_space, capacity=1)
    HackathonConfig.objects.create(event=foreign_event, enabled=True)
    HackathonCocRevision.objects.create(event=foreign_event, revision=1, body="Be considerate.")
    foreign_offer = submitted(SimpleNamespace(event=foreign_event, owner=w.other))
    offer = submitted(w)
    set_rsvp_deadline(offer, days=-1)
    set_rsvp_deadline(foreign_offer, days=-1)
    foreign_before = application_row(foreign_offer)

    assert expire_due(event_id=w.event.pk) == 1

    expired = application_row(offer)
    assert expired["state"] == "expired"
    assert expired["version"] == offer.version + 1
    foreign_after = application_row(foreign_offer)
    assert foreign_after["state"] == "offered"
    assert foreign_after == foreign_before
    assert w.bridge.calls == [(offer.registration_id, "cancel")]
    assert len(w.notices) == 1
