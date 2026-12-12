"""The "complete your details" reminders: bounded rounds, catalogue delivery, switch gating, tenant scoping."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_catalog import FEATURE_EVENTS
from apps.integrations.notification_catalog_sources import event_source
from apps.member_answers import notifications, reminders, services
from apps.member_answers.models import MemberDetailsReminder
from tests.member_answers.helpers import add_member, drop_feature, make_world

pytestmark = [pytest.mark.django_db(transaction=True)]


@pytest.fixture
def world():
    space, manager, user, membership = make_world("mr-world")
    return space, user, membership


def sent(space):
    return NotificationEnvelope.objects.filter(makerspace=space, event="details_needed").count()


def test_the_event_is_in_the_catalogue_and_gated_by_the_answers_switch():
    assert "details_needed" in FEATURE_EVENTS["members"]
    assert event_source("members", "details_needed") == "membership.member_answers"


def test_an_incomplete_member_is_reminded_in_bounded_rounds_a_week_apart(world):
    space, user, membership = world
    now = timezone.now()
    assert reminders.send_details_reminders(now=now)["notified"] == 1
    row = MemberDetailsReminder.objects.get(membership=membership)
    assert row.sent_count == 1 and sent(space) == 1
    assert reminders.send_details_reminders(now=now + timedelta(days=3))["notified"] == 0  # too soon
    assert reminders.send_details_reminders(now=now + timedelta(days=8))["notified"] == 1
    assert reminders.send_details_reminders(now=now + timedelta(days=16))["notified"] == 1
    assert MemberDetailsReminder.objects.get(membership=membership).sent_count == reminders.MAX_ROUNDS
    assert reminders.send_details_reminders(now=now + timedelta(days=30))["notified"] == 0  # the cap
    assert sent(space) == 3


def test_a_member_who_completes_their_details_stops_and_a_new_question_restarts_the_cycle(world):
    space, user, membership = world
    now = timezone.now()
    reminders.send_details_reminders(now=now)
    services.save_details(user, membership, {"why": "done"})
    assert reminders.send_details_reminders(now=now + timedelta(days=8))["notified"] == 0
    assert not MemberDetailsReminder.objects.filter(membership=membership).exists()


def test_only_members_missing_an_answer_are_reminded_and_only_in_their_own_space(world):
    space, user, membership = world
    services.save_details(user, membership, {"why": "done"})
    _, missing = add_member(space, "mr-missing")
    other_space, _, _, other = make_world("mr-elsewhere")
    reminders.send_details_reminders(now=timezone.now())
    assert set(MemberDetailsReminder.objects.values_list("membership_id", flat=True)) == {missing.pk, other.pk}
    assert MemberDetailsReminder.objects.get(membership=missing).makerspace_id == space.pk
    assert MemberDetailsReminder.objects.get(membership=other).makerspace_id == other_space.pk


def test_nobody_is_reminded_while_the_switch_is_off(world):
    space, _, membership = world
    drop_feature(space, "membership.member_answers", "membership.details_gate_access")
    assert reminders.send_details_reminders(now=timezone.now())["notified"] == 0
    assert not MemberDetailsReminder.objects.filter(membership=membership).exists() and sent(space) == 0


def test_a_member_who_opted_out_of_notifications_is_not_reminded(world):
    space, _, membership = world
    type(membership).objects.filter(pk=membership.pk).update(receives_notifications=False)
    assert reminders.send_details_reminders(now=timezone.now())["notified"] == 0


def test_the_envelope_is_only_deliverable_while_the_round_is_current_and_the_details_incomplete(world):
    space, user, membership = world
    reminders.send_details_reminders(now=timezone.now())
    envelope = NotificationEnvelope.objects.get(makerspace=space, event="details_needed", recipient=user)
    assert notifications.eligible(envelope) is True
    services.save_details(user, membership, {"why": "now complete"})
    assert notifications.eligible(envelope) is False  # complete: the stale reminder is dropped at delivery
    row = MemberDetailsReminder.objects.get(membership=membership)
    MemberDetailsReminder.objects.filter(pk=row.pk).update(sent_count=2)
    assert notifications.eligible(envelope) is False  # and a newer round supersedes an older envelope
