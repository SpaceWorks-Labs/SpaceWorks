from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.notifications_p2_broadcasts import eligible
from apps.notifications.models_broadcasts import MemberBroadcast
from apps.notifications.models_notices import SpaceNotice
from apps.notifications.notice_sweeps import run_notice_announcements
from tests.comp4.test_notice_board import post, world  # noqa: F401

pytestmark = pytest.mark.django_db


def test_scheduled_notice_uses_live_authority_and_creates_eligible_envelope(world, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, actor, client, member, _ = world
    starts_at = timezone.now() + timedelta(hours=1)
    response = post(client, space, pinned=True, starts_at=starts_at.isoformat())

    assert response.status_code == 201
    notice = SpaceNotice.objects.get(pk=response.data["id"])
    assert notice.announced_at is None

    first = run_notice_announcements(now=starts_at)
    second = run_notice_announcements(now=starts_at)
    notice.refresh_from_db()

    assert first == {"announced": 1, "skipped": 0, "failed": 0}
    assert second == {"announced": 0, "skipped": 0, "failed": 0}
    assert notice.announced_at == starts_at
    broadcast = MemberBroadcast.objects.get(makerspace=space)
    assert broadcast.created_by_id == actor.pk
    envelope = NotificationEnvelope.objects.get(
        makerspace=space, source_kind="membership.broadcast", source_id=str(broadcast.pk), recipient=member
    )
    assert eligible(envelope) is True
