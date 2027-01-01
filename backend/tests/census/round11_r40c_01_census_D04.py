"""D04 round 40C shard 01: how long sign-in codes, holds, network rules, sessions and one-time links last.

Every limit is an elapsed duration or a stored instant; the probes sit one microsecond before, at and after it, the
instant being the New York midnight that ends the scenario day. ``mfa_hold``, ``_spend_code``, the IP rule helpers run
without a database; the rows cases need one.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def probes(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def _k(module, name):
    return key("accounts." + module, name)


def _case(module, name, exercise):
    return _k(module, name), callable_case(_k(module, name), exercise)


def held(invoke, case, patch):
    end = case.bounds[1]
    for at, want in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert invoke(NS(held_until=end)) is want, (case.name, at)
    assert invoke(NS(held_until=None)) is False


def refusal(invoke, case, patch):
    from django.utils import timezone
    end = case.bounds[1]
    with timezone.override(case.space().timezone):
        for at, refused in zip(probes(case), (True, False, False), strict=True):
            freeze(patch, at)
            got = invoke(NS(held_until=end), None, "123456")
            assert (got is not None) is refused, (case.name, at)
            if refused:
                assert got.detail["held_until"] == end.isoformat()
                assert "00:00" in str(got.detail["detail"]), case.name  # the space-local wall time


def counted(invoke, case, patch):
    from apps.accounts import audit_events, mfa_hold, security_alerts
    patch.setattr(audit_events, "record_auth_event", lambda *a, **k: None)
    patch.setattr(security_alerts, "account_locked", lambda *a, **k: None)
    end = case.bounds[1]
    for at, (attempts, until) in zip(probes(case), ((mfa_hold.FAILURE_LIMIT, end),
                                                    (mfa_hold.RESUME + 1, None), (mfa_hold.RESUME + 1, None)), strict=True):
        freeze(patch, at)
        row = NS(failed_attempts=mfa_hold.FAILURE_LIMIT, held_until=end, user=None, save=lambda **k: None)
        assert invoke(row, False) is False
        assert (row.failed_attempts, row.held_until) == (attempts, until), (case.name, at)
        row = NS(failed_attempts=mfa_hold.FAILURE_LIMIT - 1, held_until=None, user=None, save=lambda **k: None)
        invoke(row, False)
        assert row.held_until == at + timedelta(hours=24), (case.name, at)  # elapsed, across both clock changes


def spend_code(invoke, case, patch):
    from apps.accounts import services_mfa
    seen = []
    patch.setattr(services_mfa, "decrypt_value", lambda value: value)
    patch.setattr(services_mfa, "matching_step", lambda secret, code, timestamp, last=None: seen.append(timestamp))
    end = case.bounds[1]
    for at, checked in zip(probes(case), (False, True, True), strict=True):
        freeze(patch, at)
        seen.clear()
        row = NS(held_until=end, secret="S", last_step=-1, recovery_digests=[])
        assert invoke(row, "123456") is False
        assert seen == ([at.timestamp()] if checked else []), (case.name, at)


def denials(invoke, case, patch):
    from apps.accounts.login_security_contract import IP_DENY
    end = case.bounds[1]
    rows = [(1, "::ffff:203.0.113.5", IP_DENY, end), (2, "::ffff:203.0.113.6", IP_DENY, None)]
    for at, listed in zip(probes(case), ([1, 2], [2], [2]), strict=True):
        freeze(patch, at)
        assert [row[0] for row in invoke(rows)] == listed, (case.name, at)
        assert [row[0] for row in invoke(rows, at)] == listed, (case.name, at)


def _lockout(case, patch):
    from ipaddress import ip_address

    from apps.accounts import ip_rule_edits
    from apps.accounts.login_security_contract import IP_ALLOW, IP_DENY
    end = case.bounds[1]
    patch.setattr(ip_rule_edits, "_rows", lambda: [(1, "203.0.113.5/32", IP_ALLOW, end)])
    for at, message in zip(probes(case), (True, True, True), strict=True):
        freeze(patch, at)
        # A block saved while the allow rule runs locks the editor out when that rule ends, and at once afterwards.
        got = ip_rule_edits.lockout_message(ip_address("203.0.113.5"), saved=("203.0.113.0/24", IP_DENY, None))
        assert bool(got) is message, (case.name, at)
    for at, message in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, at)
        # A block that itself ends at ``end`` no longer locks anyone out from that instant.
        patch.setattr(ip_rule_edits, "_rows", lambda: [])
        got = ip_rule_edits.lockout_message(ip_address("203.0.113.5"), saved=("203.0.113.0/24", IP_DENY, end))
        assert bool(got) is message, (case.name, at)


def mail_budget(invoke, case, patch):
    from rest_framework.exceptions import AuthenticationFailed

    from apps.accounts.login_security_contract import PURPOSE_RISK
    from apps.accounts.models_mfa import MFAChallenge
    from apps.accounts.password_reset_crypto import credential_fingerprint
    end = case.bounds[1]
    world = mk_world(case)
    for user in (world.member, world.stranger.actor):
        for _ in range(10 if user == world.member else 25):
            row = fill(MFAChallenge, {}, user=user, token_digest=uuid4().hex + uuid4().hex[:32],
                       context={"purpose": PURPOSE_RISK}, expires_at=end,
                       credential_fingerprint=credential_fingerprint(user, user.email))
            stamp(row, created_at=end - timedelta(hours=1))
    for at, refused in zip(probes(case), (True, True, False), strict=True):
        freeze(patch, at)
        if refused:
            with pytest.raises(AuthenticationFailed):
                invoke(world.member)
        else:
            invoke(world.member)


def live_tokens(invoke, case, patch):
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
    end = case.bounds[1]
    for at, ended in zip(probes(case), (1, 0, 0), strict=True):
        world = mk_world(case)
        for user in (world.member, world.stranger.actor):
            OutstandingToken.objects.create(user=user, jti=uuid4().hex, token="t", expires_at=end)
        freeze(patch, at)
        assert invoke(world.member) == ended, (case.name, at)
        assert not BlacklistedToken.objects.filter(token__user=world.stranger.actor).exists()


def revoke_sessions(invoke, case, patch):
    from django.contrib.sessions.backends.db import SessionStore
    from django.contrib.sessions.models import Session
    end = case.bounds[1]
    for at, ended in zip(probes(case), (1, 0, 0), strict=True):
        world = mk_world(case)
        keys = []
        for user in (world.member, world.stranger.actor):
            store = SessionStore()
            store["_auth_user_id"] = str(user.pk)
            store.create()
            Session.objects.filter(pk=store.session_key).update(expire_date=end)
            keys.append(store.session_key)
        freeze(patch, at)
        assert invoke(world.member, now=at)["django_sessions"] == ended, (case.name, at)
        assert Session.objects.filter(pk=keys[1]).exists(), "another account's session stays"


CASES = dict((
    _case("mfa_hold", "held", held),
    _case("mfa_hold", "refusal", refusal),
    _case("mfa_hold", "counted", counted),
    _case("services_mfa", "_spend_code", spend_code),
    _case("ip_rules", "denials_that_start", denials),
    _case("login_code_flow", "assert_mail_budget", mail_budget),
    _case("services_tokens", "blacklist_live_tokens", live_tokens),
    _case("credential_revocation_helpers", "revoke_authentication", revoke_sessions),
))
for _name in ("lockout_message", "lockout_message.refused"):  # the closure is driven through its owner
    CASES[_k("ip_rule_edits", _name)] = _lockout
DATABASE_CASES = {_k("login_code_flow", "assert_mail_budget"), _k("services_tokens", "blacklist_live_tokens"),
                  _k("credential_revocation_helpers", "revoke_authentication")}
