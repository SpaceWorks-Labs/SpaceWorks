"""D15 notice proof for `join_followup` (decision 223 (k)): exactly the right attendees of the right space, once."""
import pytest

from apps.events import join_followup
from apps.integrations.models import NotificationPreference
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_resolution import eligible, target_eligible
from apps.makerspaces.models import CommunityPolicy, MakerspaceMembership
from apps.notifications.models_inbox import MemberNotificationPreference
from tests.events.test_join_funnel_223 import _attended, _world
from tests.makerspaces.test_guest_passes import _sponsor
from tests.makerspaces.test_membership_j1 import member_role, user

pytestmark = pytest.mark.django_db(transaction=True)


def _opted_in(slug):
    space = _world(slug)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"email"})
    space.save(update_fields=["enabled_modules"])
    CommunityPolicy.objects.create(makerspace=space, join_followup_enabled=True, join_followup_delay_hours=24)
    NotificationPreference.objects.create(makerspace=space, feature="members", channel="email", enabled=True)  # off by default
    return space


def _envelopes(space):
    return NotificationEnvelope.objects.filter(makerspace=space, event="join_followup")


def _attendee(space, name):
    person = user(name)
    _attended(space, person, ended_hours_ago=30)
    return person


def test_join_followup_reaches_only_non_members_of_that_space_who_still_want_it_and_only_once():
    space, quiet_space = _opted_in("jfp-host"), _world("jfp-not-opted-in")
    visitor, member = _attendee(space, "jfp-visitor"), _sponsor(space, "jfp-member")
    _attended(space, member, ended_hours_ago=30)
    left, blocked, switched_off = (_attendee(space, name) for name in ("jfp-left", "jfp-blocked", "jfp-off"))
    MakerspaceMembership.objects.create(makerspace=space, user=left, role="custom", status="revoked",
                                        assigned_role=member_role(space))
    blocked.access_status = "suspended"
    blocked.save(update_fields=["access_status"])
    MemberNotificationPreference.objects.create(makerspace=space, user=switched_off, feature="members",
                                                channel="email", enabled=False)
    _attendee(quiet_space, "jfp-elsewhere")

    join_followup.send_join_followups()
    join_followup.send_join_followups()

    assert not NotificationEnvelope.objects.filter(makerspace=quiet_space, event="join_followup").exists()
    sent = list(_envelopes(space))
    assert len(sent) == len({row.recipient_id for row in sent})
    assert member.pk not in {row.recipient_id for row in sent}
    deliverable = {row.recipient_id: row for row in sent if eligible(row)}
    assert set(deliverable) == {visitor.pk, switched_off.pk}
    assert target_eligible(deliverable[visitor.pk], "email")
    assert not target_eligible(deliverable[switched_off.pk], "email")


def test_a_join_followup_that_fails_to_send_is_tried_again_and_stops_nobody_else(monkeypatch):
    space = _opted_in("jfp-failing")
    first, second = _attendee(space, "jfp-first"), _attendee(space, "jfp-second")
    real = join_followup.fanout

    def failing_for_first(**kwargs):
        if kwargs["owner"].pk == first.pk:
            raise RuntimeError("outbox down")
        return real(**kwargs)

    monkeypatch.setattr(join_followup, "fanout", failing_for_first)
    join_followup.send_join_followups()
    assert [row.recipient_id for row in _envelopes(space)] == [second.pk]

    monkeypatch.setattr(join_followup, "fanout", real)
    join_followup.send_join_followups()
    assert sorted(row.recipient_id for row in _envelopes(space)) == sorted([first.pk, second.pk])
