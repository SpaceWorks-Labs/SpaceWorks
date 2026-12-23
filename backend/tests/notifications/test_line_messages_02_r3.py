"""line-messages-02-r3 F1 (decision 2075): the go-live sweep announces a notice under the space's own authority
when the poster is gone or no longer manages members; a person's broadcast never borrows that authority."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.notifications_p2_broadcasts import eligible, notify_broadcast
from apps.notifications.models_broadcasts import MemberBroadcast
from apps.notifications.models_notices import SpaceNotice
from apps.notifications.notice_sweeps import run_notice_announcements
from tests.accounts.account_factories import make_staff
from tests.comp4.test_notice_board import post, world  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _member_envelopes(space, member):
    return NotificationEnvelope.objects.filter(makerspace=space, source_kind="membership.broadcast",
                                               recipient=member)


def test_creator_less_and_lapsed_poster_notices_are_announced_once_as_the_space(world, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _admin, client, member, _ = world
    starts_at = timezone.now() + timedelta(hours=1)
    orphan = post(client, space, pinned=True, starts_at=starts_at.isoformat()).data["id"]
    SpaceNotice.objects.filter(pk=orphan).update(created_by=None, updated_by=None)
    lapsed_poster = make_staff(space, username="notice-lapsed-admin")
    lapsed = post(authenticated_client(lapsed_poster), space, pinned=True, starts_at=starts_at.isoformat()).data["id"]
    MakerspaceMembership.staff_tracks.filter(user=lapsed_poster, makerspace=space).update(status="revoked")

    assert run_notice_announcements(now=starts_at) == {"announced": 2, "skipped": 0, "failed": 0}
    assert run_notice_announcements(now=starts_at) == {"announced": 0, "skipped": 0, "failed": 0}

    assert set(SpaceNotice.objects.filter(pk__in=[orphan, lapsed]).values_list("announced_at", flat=True)) == {starts_at}
    broadcasts = MemberBroadcast.objects.filter(makerspace=space)
    assert broadcasts.count() == 2 and not broadcasts.exclude(created_by=None).exists()
    envelopes = list(_member_envelopes(space, member))
    assert sorted(envelope.source_id for envelope in envelopes) == sorted(str(row.pk) for row in broadcasts)
    assert all(eligible(envelope) for envelope in envelopes)
    announced = AuditLog.objects.filter(makerspace=space, action="notice.announced")
    assert sorted(row.target_id for row in announced) == sorted([str(orphan), str(lapsed)])
    assert not announced.exclude(actor=None).exists()  # the space announced, not a person
    assert not AuditLog.objects.filter(makerspace=space, action="notice.announce_skipped").exists()


def test_a_person_broadcast_whose_creator_is_gone_stays_undeliverable(world, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _admin, _client, member, _ = world
    row = MemberBroadcast.objects.create(makerspace=space, created_by=None, title="Hours", body="Open late.")
    notify_broadcast(row, user_id=member.pk, segment={})
    envelope = _member_envelopes(space, member).get(source_id=str(row.pk))
    assert "authority" not in envelope.context
    assert eligible(envelope) is False


# line-messages-02-r4 F4: each guard on the space-authority marker, pinned on its own. `_sender_may_send` is
# asserted directly as well, so a test cannot pass only because the segment happens to select nobody.

def test_the_space_marker_never_carries_a_narrowed_segment(world, settings):
    from apps.makerspaces.notifications_p2_broadcasts import _sender_may_send
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _admin, _client, member, _ = world
    row = MemberBroadcast.objects.create(makerspace=space, created_by=None, title="Hours", body="Open late.")
    notify_broadcast(row, user_id=member.pk, segment={"status": "active"}, space_authority=True)
    envelope = _member_envelopes(space, member).get(source_id=str(row.pk))
    assert envelope.context == {"segment": {"status": "active"}, "authority": "space"}
    assert _sender_may_send(envelope, row, {"status": "active"}, space) is False  # fails without `segment == {}`
    assert eligible(envelope) is False


def test_the_space_marker_never_overrides_a_live_creators_lost_authority(world, settings):
    from apps.makerspaces.notifications_p2_broadcasts import _sender_may_send
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _admin, _client, member, _ = world
    lapsed = make_staff(space, username="broadcast-lapsed-admin")
    row = MemberBroadcast.objects.create(makerspace=space, created_by=lapsed, title="Hours", body="Open late.")
    MakerspaceMembership.staff_tracks.filter(user=lapsed, makerspace=space).update(status="revoked")
    notify_broadcast(row, user_id=member.pk, segment={}, space_authority=True)
    envelope = _member_envelopes(space, member).get(source_id=str(row.pk))
    assert envelope.context.get("authority") == "space"
    row = MemberBroadcast.objects.select_related("created_by").get(pk=row.pk)  # a fresh actor, no cached roles
    assert _sender_may_send(envelope, row, {}, space) is False  # fails if the marker is checked before the creator
    assert eligible(envelope) is False
