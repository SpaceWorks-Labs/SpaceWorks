"""Round 32 lane C, shard 04 (decisions 627, 760, 1016): presence sessions - elapsed check-in window and end stamp.

A persisted New York space with a geofence (``tests.presence.fence_helpers``) and an active member, in autocommit (``TRANSACTIONAL_CASES``) exactly like the presence suite, which
takes ``tenant_write`` locks.

* ``services._create``  a session lasts ``duration`` ELAPSED minutes from the call instant (never a calendar span), and a repeat call returns the SAME session only while
  ``expires_at > now`` (STRICT): with a 60-minute session ending exactly at the scenario's next local midnight (``end``), ``end - 1us`` returns it, ``end`` opens a new one and closes
  the first as ``expired`` stamped ``end``
* ``services.end_session``  the member ending their own session stamps ``ended_at`` with the call instant (``end - 1us``, ``end``, ``end + 1us``)
"""
from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.db import transaction

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

MINUTES = 60


def presence_world(case):
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceRole
    from tests.presence.fence_helpers import fence
    tag = "r32c-" + uuid4().hex[:10]
    space = fence(Makerspace.objects.create(name=tag, slug=tag, timezone=ZoneInfo("America/New_York").key))
    user = User.objects.create_user(username=tag + "-m", email=f"{tag}@example.test", password="password")
    role = MakerspaceRole.objects.get(makerspace=space, slug="member")
    membership = MakerspaceMembership.objects.create(makerspace=space, user=user, assigned_role=role, role="custom", status="active")
    return space, user, membership


def create_window(invoke, case, patch):
    from apps.presence.models import PresenceSession
    space, user, membership = presence_world(case)
    end = case.bounds[1]
    started = end - timedelta(minutes=MINUTES)

    def call(at):
        freeze(patch, at)
        with transaction.atomic():  # ``_rows`` locks the member's sessions; the product calls it inside ``tenant_write``
            return invoke(user, space, membership, MINUTES, actor=user, status="visiting")

    first = call(started)
    assert (first.started_at, first.expires_at) == (started, end), case.name
    assert call(end - EDGE).pk == first.pk, case.name  # still live one microsecond before the end
    second = call(end)
    assert second.pk != first.pk and (second.started_at, second.expires_at) == (end, end + timedelta(minutes=MINUTES)), case.name
    first = PresenceSession.objects.get(pk=first.pk)
    assert first.ended_at == end and first.end_reason == PresenceSession.EndReason.EXPIRED, (case.name, first.ended_at, first.end_reason)


def end_stamp(invoke, case, patch):
    from apps.presence import services
    from apps.presence.models import PresenceSession
    from tests.presence.fence_helpers import INSIDE
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        space, user, membership = presence_world(case)
        freeze(patch, at)
        session = services.start_session(user, space, MINUTES, **INSIDE)
        invoke(user, space)
        stored = PresenceSession.objects.get(pk=session.pk)
        assert stored.ended_at == at and stored.end_reason == PresenceSession.EndReason.USER_ENDED, (case.name, at, stored.ended_at)


_C, _E = key("presence.services", "_create"), key("presence.services", "end_session")
CASES = {_C: callable_case(_C, create_window), _E: callable_case(_E, end_stamp)}
TRANSACTIONAL_CASES = frozenset(CASES)
