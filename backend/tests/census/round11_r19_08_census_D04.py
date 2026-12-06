"""Round 19 shard 08 (decisions 627, 898-elapsed, 760): events speaker invitations, personal calendar feeds and short links.

* ``speaker_identity.invite_speaker``   the invitation lives ``CLAIM_LIFETIME`` (14 days, ELAPSED: a link-lifetime window, not a tenant day) from the clock
* ``speaker_identity.claim_speaker``    claimable while ``claim_expires_at > now`` (STRICT: dead AT the stored instant)
* ``speaker_identity.remove_speaker``   records the clock
* ``calendar_feed_tokens.issue_or_rotate`` / ``revoke``, ``services_calendar_feeds.issue_or_rotate_feed`` / ``revoke_feed``  a rotation / revocation records the clock and re-enables / kills the link
* ``short_links.regenerate``            retires the live code AT the clock and issues a new one
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r18_world_census_D04 import member_world
from tests.census.round11_r19_world_census_D04 import DAY, mk_world, stored, tenants
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

_E = "events."


def _event(tenant, value, **extra):
    from apps.events.models import Event
    return fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=value + 30 * DAY, ends_at=value + 31 * DAY, **extra)


def _speaker(tenant, value):
    from apps.events.models import EventSpeaker
    from apps.events.speaker_identity import _digest
    token = uuid4().hex
    row = EventSpeaker.objects.create(makerspace=tenant.space, event=_event(tenant, value), display_name="Census", assigned_by=tenant.actor,
                                      claim_token_digest=_digest(token), claim_expires_at=value)
    row._token = token
    return row


def _claim(invoke, tenant, at, row):
    from rest_framework.exceptions import NotFound
    try:
        invoke(row._token, actor=tenant.member)
    except NotFound:
        return False
    return True


def _remove(invoke, tenant, at, row):
    assert invoke(row, actor=tenant.actor).removed_at == at, at
    return True


def invite_speaker(invoke, case, patch):
    from apps.events.speaker_identity import CLAIM_LIFETIME
    own = tenants(mk_world(case))[0]
    for now in (case.now, case.bounds[1]):
        freeze(patch, now)
        speaker, link = invoke(_event(own, now), actor=own.actor, name="Census speaker")
        assert speaker.claim_expires_at == now + CLAIM_LIFETIME and CLAIM_LIFETIME == timedelta(days=14), (case.name, now)  # elapsed, not 14 local days
        assert "speaker-claim#token=" in link, case.name


def feed_tokens(invoke, case, patch):
    """``issue_or_rotate``: the first call creates, a later one rotates (``rotated_at`` = the clock) and re-enables a revoked link."""
    from apps.events.models import PersonalCalendarFeed
    own = tenants(mk_world(case))[0]
    freeze(patch, case.now)
    row, raw = invoke(own.space, own.member, "shifts")
    assert row.rotated_at is None and row.revoked_at is None and len(raw) == 43, case.name
    freeze(patch, case.bounds[1])
    again, raw2 = invoke(own.space, own.member, "shifts")
    assert again.pk == row.pk and raw2 != raw and PersonalCalendarFeed.objects.get(pk=row.pk).rotated_at == case.bounds[1], case.name


def feed_revoke(invoke, case, patch):
    from apps.events.calendar_feed_tokens import issue_or_rotate
    from apps.events.models import PersonalCalendarFeed
    own = tenants(mk_world(case))[0]
    assert invoke(own.space, own.member, "shifts") is False, case.name
    issue_or_rotate(own.space, own.member, "shifts")
    freeze(patch, case.bounds[1])
    assert invoke(own.space, own.member, "shifts") is True, case.name
    assert PersonalCalendarFeed.objects.get(makerspace=own.space, user=own.member, kind="shifts").revoked_at == case.bounds[1], case.name
    assert invoke(own.space, own.member, "shifts") is False, case.name  # already revoked


def member_feed_issue(invoke, case, patch):
    from apps.events.models import MemberCalendarFeed
    w = member_world(case)
    freeze(patch, case.now)
    invoke(w.membership, actor=w.member)
    assert MemberCalendarFeed.objects.get(membership=w.membership).rotated_at is None, case.name  # first call creates
    freeze(patch, case.bounds[1])
    invoke(w.membership, actor=w.member)
    row = MemberCalendarFeed.objects.get(membership=w.membership)
    assert row.rotated_at == case.bounds[1] and row.revoked_at is None, case.name


def member_feed_revoke(invoke, case, patch):
    from apps.events.models import MemberCalendarFeed
    from apps.events.services_calendar_feeds import issue_or_rotate_feed
    w = member_world(case)
    assert invoke(w.membership, actor=w.member) is False, case.name
    issue_or_rotate_feed(w.membership, actor=w.member)
    freeze(patch, case.bounds[1])
    assert invoke(w.membership, actor=w.member) is True, case.name
    assert MemberCalendarFeed.objects.get(membership=w.membership).revoked_at == case.bounds[1], case.name


def regenerate(invoke, case, patch):
    from apps.events import feature_gates
    own = tenants(mk_world(case))[0]
    patch.setattr(feature_gates, "feature_enabled", lambda space, feature: True)
    event = _event(own, case.now)
    freeze(patch, case.now)
    first = invoke(event, actor=own.actor)
    freeze(patch, case.bounds[1])
    second = invoke(event, actor=own.actor)
    first.refresh_from_db()
    assert first.retired_at == case.bounds[1] and second.retired_at is None and second.code != first.code, case.name


def _case(module, name, exercise):
    operation = key(_E + module, name)
    return operation, callable_case(operation, exercise)


_CLAIM, _REMOVE = key(_E + "speaker_identity", "claim_speaker"), key(_E + "speaker_identity", "remove_speaker")
CASES = dict((
    _case("speaker_identity", "invite_speaker", invite_speaker),
    _case("calendar_feed_tokens", "issue_or_rotate", feed_tokens), _case("calendar_feed_tokens", "revoke", feed_revoke),
    _case("services_calendar_feeds", "issue_or_rotate_feed", member_feed_issue), _case("services_calendar_feeds", "revoke_feed", member_feed_revoke),
    _case("short_links", "regenerate", regenerate),
))
CASES[_CLAIM] = stored(_CLAIM, ((_speaker, "live_gt", timedelta()),), _claim, scoped=False, flag=True, per_probe=True)
CASES[_REMOVE] = stored(_REMOVE, ((_speaker, (True, True, True), timedelta()),), _remove, scoped=False, flag=True, per_probe=True)
DATABASE_CASES = set(CASES)
