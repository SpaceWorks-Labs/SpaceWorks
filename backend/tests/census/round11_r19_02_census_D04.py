"""Round 19 shard 02 (decisions 627, 760): hosted-IdP token freshness, the teammate rate limit, the details-reminder spacing and the pinned-notice announcement.

Every window here is an ELAPSED duration (a 5 minute token freshness + clock skew, a 1 hour abuse window, a 7 day reminder spacing) or the instant a notice
STARTS, not a tenant calendar day (decision 898 family), so the proof is the exact microsecond rule, in a space whose local midnight differs from UTC.

* ``social_hosted_idp._assert_fresh``  ``iat`` accepted in ``[now - 5 min - skew, now + skew]`` (both ends INCLUSIVE, one microsecond either side refused)
* ``social_hosted_idp.spend_token``    the replay ledger row expires at ``exp + skew`` (elapsed) and a second spend of the same token is refused
* ``views_hosted_idp._verified``       burns the nonce FIRST, then verifies at the request clock
* ``showcase_teammate_consent.enforce_rate_limit``  an audited add or invite counts through one elapsed hour
* ``member_answers.reminders.claim_round``  a next round is due when ``now - last_sent_at >= 7 d`` (INCLUSIVE); ``send_details_reminders`` passes ONE clock to every space
* ``notices._announce_if_due`` / ``post`` / ``update``  a pinned notice is announced once and only when ``starts_at <= now``
* ``notice_sweeps.run_notice_announcements``  the hourly sweep announces a pinned notice from ``starts_at <= now`` (INCLUSIVE)
"""
from datetime import timedelta

import jwt
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import freeze_module
from tests.census.round11_r19_world_census_D04 import EDGE, make, mk_world, refetched, stored
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import key

HOUR, SPACING, FRESH = timedelta(hours=1), timedelta(days=7), timedelta(minutes=5)


def assert_fresh(invoke, case, patch):
    from django.conf import settings
    from apps.accounts.models_oidc import OidcProviderKind
    from apps.accounts.social_jwt import SocialTokenError
    now, skew = case.now, timedelta(seconds=settings.SOCIAL_AUTH_CLOCK_SKEW_SECONDS)
    oldest, newest = (now - FRESH - skew).timestamp(), (now + skew).timestamp()

    def accepted(iat, at):
        try:
            invoke({"iat": iat}, OidcProviderKind.SUPABASE, at)
        except SocialTokenError:
            return False
        return True
    assert accepted(oldest, now) and not accepted(oldest, now + EDGE), case.name  # stale by one microsecond
    assert accepted(newest, now) and not accepted(newest, now - EDGE), case.name  # ahead of the clock by one microsecond
    assert accepted(now.timestamp(), now), case.name


def spend_token(invoke, case, patch):
    from django.conf import settings
    from apps.accounts.models_hosted_idp import HostedIdpConsumedToken
    from apps.accounts.social_hosted_idp import HostedTokenReplayed, token_sha256
    skew = timedelta(seconds=settings.SOCIAL_AUTH_CLOCK_SKEW_SECONDS)
    start, end = case.bounds
    for exp in (start, end):
        token = "aGVhZGVy." + jwt.utils.base64url_encode((case.name + exp.isoformat()).encode()).decode() + ".c2ln"  # the ledger hashes header + payload only
        row = NS(provider_key="census-" + case.name)
        invoke(token, provider_row=row, claims={"exp": int(exp.timestamp())})
        stored_at = HostedIdpConsumedToken.objects.get(provider=row.provider_key, token_sha256=token_sha256(token)).expires_at
        assert stored_at == exp + skew, (case.name, stored_at)  # an elapsed offset, never a local day
        try:
            invoke(token, provider_row=row, claims={"exp": int(exp.timestamp())})
        except HostedTokenReplayed:
            continue
        raise AssertionError("a token may be spent once")


def verified(invoke, case, patch):
    from apps.accounts import views_hosted_idp
    calls = []
    patch.setattr(views_hosted_idp, "consume_social_nonce", lambda request, **values: calls.append(("nonce", values["raw"])))
    patch.setattr(views_hosted_idp, "verify_hosted_token", lambda token, **values: calls.append(("verify", token, values["now"])) or {"sub": "s"})
    freeze(patch, case.now)
    assert invoke(NS(), NS(provider_key="p"), {"nonce": "n", "token": "t"}) == {"sub": "s"}
    assert calls == [("nonce", "n"), ("verify", "t", case.now)], case.name  # nonce spent first, token judged at the request clock


def _rate_limit(invoke, case, patch):
    import pytest

    from apps.audit import services as audit
    from apps.makerspaces import showcase_teammate_consent
    from rest_framework.exceptions import Throttled

    end = case.bounds[1]
    patch.setattr(showcase_teammate_consent, "ADDS_PER_HOUR", 1)
    freeze_module(patch, audit, end - HOUR)
    for action in ("member.project_teammate_added", "member.project_invite_sent"):
        actor = seed_world(case.now).actor
        audit.record(actor, action)
        for at in (end - EDGE, end):
            freeze(patch, at)
            with pytest.raises(Throttled) as refused:
                invoke(actor)
            assert (refused.value.status_code, refused.value.get_codes()) == (429, "throttled")
        freeze(patch, end + EDGE)
        assert invoke(actor) is None


def _reminder(tenant, value):
    from apps.makerspaces.models import MakerspaceMembership
    from apps.member_answers.models import MemberDetailsReminder
    membership = MakerspaceMembership.objects.get(user=tenant.member, makerspace=tenant.space)
    MemberDetailsReminder.objects.filter(membership=membership).delete()
    return MemberDetailsReminder.objects.create(makerspace=tenant.space, membership=membership, sent_count=1, last_sent_at=value)


def _claim(invoke, tenant, at, row):
    return invoke(tenant.space, row.membership, at)


def details_sweep(invoke, case, patch):
    from apps.member_answers import reminders
    w = mk_world(case)
    seen = []
    patch.setattr("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: [w.space.pk])
    patch.setattr(reminders, "remind_space", lambda space, now: seen.append((space.pk, now)) or 2)
    freeze(patch, case.now)
    assert invoke()["notified"] == 2 and seen == [(w.space.pk, case.now)], (case.name, seen)
    seen.clear()
    assert invoke(now=case.bounds[1])["notified"] == 2 and seen == [(w.space.pk, case.bounds[1])], case.name


def _pinned(tenant, value):
    return refetched(make("apps.notifications.models_notices.SpaceNotice", "starts_at", pinned=True, ends_at=None, title="Census", body="b",
                          created_by=lambda t, v: t.actor, updated_by=lambda t, v: t.actor))(tenant, value)


def _board(patch, broadcasts):
    from apps.notifications import notices
    from apps.makerspaces import notifications_p2_broadcasts
    patch.setattr(notices, "board_on", lambda space: True)
    patch.setattr(notices, "require_board", lambda space: space)
    patch.setattr(notices, "feature_enabled", lambda space, feature: True)
    patch.setattr(notifications_p2_broadcasts, "notify_broadcast", lambda broadcast, **values: broadcasts.append(values["user_id"]))


def _announced(row):
    return type(row).objects.get(pk=row.pk).announced_at is not None


def _announce_call(invoke, tenant, at, row):
    invoke(tenant.actor, tenant.space, row, at)
    return _announced(row)


def _sweep_call(invoke, tenant, at, row):
    invoke(now=at)
    return _announced(row)


def _post_call(invoke, tenant, at, row):
    from apps.notifications.models_notices import SpaceNotice
    SpaceNotice.objects.filter(pk=row.pk).delete()
    notice = invoke(tenant.actor, tenant.space.pk, {"title": "Census", "body": "b", "pinned": True, "starts_at": row.starts_at})
    return _announced(notice)


def _update_call(invoke, tenant, at, row):
    from apps.notifications.models_notices import SpaceNotice
    SpaceNotice.objects.filter(pk=row.pk).update(pinned=False, announced_at=None)
    invoke(tenant.actor, tenant.space.pk, row.pk, {"pinned": True})
    return _announced(row)


def _notice_row(name, call, module="notifications.notices"):
    operation = key(module, name)
    broadcasts = []
    return operation, stored(operation, ((_pinned, "due_lte", timedelta()),), call, scoped=False, flag=True, per_probe=True,
                             prepare=lambda patch: _board(patch, broadcasts))


CASES = dict((
    _notice_row("_announce_if_due", _announce_call),
    _notice_row("post", _post_call),
    _notice_row("update", _update_call),
    _notice_row("run_notice_announcements", _sweep_call, "notifications.notice_sweeps"),
))
for _name, _exercise in (("social_hosted_idp._assert_fresh", assert_fresh), ("social_hosted_idp.spend_token", spend_token)):
    _module, _function = _name.split(".")
    CASES[key("accounts." + _module, _function)] = callable_case(key("accounts." + _module, _function), _exercise)
CASES[key("accounts.views_hosted_idp", "_verified")] = callable_case(key("accounts.views_hosted_idp", "_verified"), verified)
_RATE = key("makerspaces.showcase_teammate_consent", "enforce_rate_limit")
CASES[_RATE] = callable_case(_RATE, _rate_limit)
_CLAIM = key("member_answers.reminders", "claim_round")
CASES[_CLAIM] = stored(_CLAIM, ((_reminder, "due_lte", SPACING),), _claim, scoped=False, per_probe=True, flag=True)
_DETAILS = key("member_answers.reminders", "send_details_reminders")
CASES[_DETAILS] = callable_case(_DETAILS, details_sweep)
DATABASE_CASES = set(CASES) - {key("accounts.social_hosted_idp", "_assert_fresh"), key("accounts.views_hosted_idp", "_verified")}
