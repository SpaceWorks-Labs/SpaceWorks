"""B01 r4 F2 and F3 against PostgreSQL: the sweep for applications-only spaces (decision 2316) and
giving up one's own entry while the audience gate refuses (decision 2315)."""
from datetime import timedelta

import pytest
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.events.hackathons import admission_rsvp, admission_transactions
from apps.events.hackathons.admission_models import HackathonApplication
from apps.events.models import Event
from apps.events.tasks_programme import sweep_admission_deadlines_task
from apps.makerspaces.platform import feature_enabled
from tests.events.programme.admission.test_support import cmd, submitted, world  # noqa: F401
from tests.events.ticketing_helpers import account

pytestmark = pytest.mark.django_db(transaction=True)


def _applications_only(world, monkeypatch):
    world.space.enabled_features = [*world.space.enabled_features, "events.applications"]
    world.space.save(update_fields=["enabled_features"])
    monkeypatch.setattr(admission_transactions, "feature_enabled", feature_enabled)  # the real switches


def _due(application, ago):
    HackathonApplication.objects.filter(pk=application.pk).update(rsvp_due_at=timezone.now() - ago)


def test_an_applications_only_space_ends_the_offer_and_promotes(world, monkeypatch):
    _applications_only(world, monkeypatch)
    lapsed = submitted(world, state="offered")
    waiter = submitted(world, member=world.other, state="waitlisted")
    _due(lapsed, timedelta(minutes=10))

    assert sweep_admission_deadlines_task.run() == 1

    lapsed.refresh_from_db()
    waiter.refresh_from_db()
    assert (lapsed.state, waiter.state) == ("expired", "offered")


@pytest.mark.parametrize("days_to_start", [1, 7])
def test_an_offer_nobody_swept_is_renewed_once_with_its_notice(world, monkeypatch, days_to_start):
    """48 hours, or the event's start when that comes first."""
    start = timezone.now() + timedelta(days=days_to_start)
    Event.objects.filter(pk=world.event.pk).update(starts_at=start, ends_at=start + timedelta(hours=2))
    _applications_only(world, monkeypatch)
    missed = submitted(world, state="offered")
    _due(missed, timedelta(days=3))
    before = timezone.now()

    sweep_admission_deadlines_task.run()
    missed.refresh_from_db()
    renewed = (missed.rsvp_due_at, missed.version)
    sweep_admission_deadlines_task.run()
    missed.refresh_from_db()

    assert missed.state == "offered" and (missed.rsvp_due_at, missed.version) == renewed
    if days_to_start == 1:
        assert missed.rsvp_due_at == start
    else:
        assert timedelta(hours=47) < missed.rsvp_due_at - before < timedelta(hours=49)
    assert [n["kind"] for n in world.notices] == ["rsvp_extended"]


def _audience_off(world):
    world.space.enabled_features = [key for key in world.space.enabled_features if key != "events.account_registration"]
    world.space.save(update_fields=["enabled_features"])


def _decline(world, actor, application):
    return admission_rsvp.rsvp(event_id=world.event.pk, actor=actor,
                               data=cmd(application.version, decision="decline"))


def _withdraw(world, actor, application):
    return admission_rsvp.withdraw(event_id=world.event.pk, actor=actor,
                                   data=cmd(application.version, reason_code="participant_withdrew"))


@pytest.mark.parametrize(("state", "leave", "after"), [
    ("offered", _decline, "declined"), ("waitlisted", _withdraw, "withdrawn")])
def test_leaving_works_with_the_audience_feature_off(world, state, leave, after):
    application = submitted(world, state=state)
    _audience_off(world)

    leave(world, world.owner, application)

    application.refresh_from_db()
    assert application.state == after


def test_accepting_stays_refused_with_the_audience_feature_off(world):
    application = submitted(world, state="offered")
    _audience_off(world)
    with pytest.raises(ValidationError):
        admission_rsvp.rsvp(event_id=world.event.pk, actor=world.owner,
                            data=cmd(application.version, decision="accept"))


@pytest.mark.parametrize(("state", "leave"), [("offered", _decline), ("waitlisted", _withdraw)])
def test_another_account_cannot_give_up_the_entry(world, state, leave):
    application = submitted(world, state=state)
    _audience_off(world)

    with pytest.raises(Http404):
        leave(world, account("a-stranger"), application)

    application.refresh_from_db()
    assert application.state == state
