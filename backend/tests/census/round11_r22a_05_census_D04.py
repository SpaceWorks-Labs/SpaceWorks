"""Round 22A shard 05 (decisions 627, 760, 898): account challenge lifetimes, PII windows, alert retry and the Apple revocation stamp.

Every lifetime here is an ELAPSED duration or a stored instant (a 30 minute PII window, the MFA / sign-in code TTL, ``2 ** attempts`` minutes of alert backoff), never a tenant day, so the proof is the exact
microsecond rule on persisted rows in a New York space.

* ``views_pii_access._status``        a PII window is listed while ``expires_at > now`` (strict, after lapsed windows are closed)
* ``pii_presentation._scopes``        the per-viewer cache lives until the first window's ``expires_at`` (``now < until``): AT the instant the windows are recomputed and the lapsed one drops out
* ``security_alert_delivery._finish``  a retried alert is re-armed ``2 ** attempts`` minutes after the clock (elapsed), a sent one clears the retry time
* ``apple_revocation.snapshot_credential``  the queue row is stamped with the deletion request instant, else the clock
* ``mfa_challenges.start``            a challenge expires ``MFA_CHALLENGE_TTL_SECONDS`` after the clock (``LOGIN_CODE_TTL_SECONDS`` for the unusual-sign-in code)
* ``mfa_challenges._locked``          a challenge is usable while ``expires_at > now`` (strict)
* ``login_code_flow.resend``          a sign-in code resends while ``expires_at > now`` (strict)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def _k(module, name):
    return key(module, name)


def _root():
    from apps.accounts.models import User
    name = "r22a-" + uuid4().hex[:10]
    return User.objects.create_superuser(name, email=f"{name}@example.test", password="x" * 20)


def pii_status(invoke, case, patch):
    from apps.accounts.models_pii_access import PlatformPiiAccessGrant
    end = case.bounds[1]
    for at, listed in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        world = mk_world(case)
        root = _root()
        grant = fill(PlatformPiiAccessGrant, {}, actor=root, makerspace=world.space, reason="Investigating a disputed loan", opened_at=end - timedelta(minutes=30), expires_at=end)
        freeze(patch, at)
        data = invoke(NS(user=root), world.space).data
        assert (str(grant.pk) in {str(row["id"]) for row in data["space_grants"]}) is listed, (case.name, at)


def pii_scopes(invoke, case, patch):
    from apps.accounts.models_pii_access import PlatformPiiAccessGrant
    end = case.bounds[1]
    for at, still_cached in zip((end - EDGE, end), (True, False), strict=True):
        world, root = mk_world(case), _root()
        fill(PlatformPiiAccessGrant, {}, actor=root, makerspace=world.space, reason="Investigating a disputed loan", opened_at=end - timedelta(minutes=30), expires_at=end)
        freeze(patch, end - 2 * EDGE)
        spaces, _ = invoke(root)
        assert spaces == {world.space.pk}, (case.name, "the open window is in scope")
        freeze(patch, at)
        spaces, _ = invoke(root)  # cached until the first expiry: strict ``now < until``
        assert (spaces == {world.space.pk}) is still_cached, (case.name, at)


def alert_finish(invoke, case, patch):
    from apps.accounts.models_login_risk import SecurityAlert
    end = case.bounds[1]
    freeze(patch, end)
    for state, attempts in (("retry", 1), ("retry", 3), ("sent", 3)):
        world = mk_world(case)
        row = fill(SecurityAlert, {}, user=world.member, kind="new_device", nonce_digest=uuid4().hex + uuid4().hex[:32], sent_at=end - timedelta(hours=1), expires_at=end + timedelta(days=1),
                   delivery_attempts=attempts, network_label="n", ua_label="u")
        invoke(row, state)
        row.refresh_from_db()
        want = end + timedelta(minutes=2 ** attempts) if state == "retry" else None
        assert row.delivery_retry_at == want and row.delivery_state == state, (case.name, state, attempts)  # elapsed minutes, never a local day
        assert (row.network_label is None) is (state == "sent"), case.name


def apple_snapshot(invoke, case, patch):
    from apps.accounts.models_account_purge import AppleRevocation
    start, end = case.bounds
    freeze(patch, end)
    for requested in (None, start):
        world = mk_world(case)
        world.member.deletion_requested_at = requested
        credential = NS(client_id="r22a-" + uuid4().hex[:8], version=uuid4(), pk=7, token_ciphertext="x")
        row = invoke(world.member, credential)
        assert AppleRevocation.objects.get(pk=row.pk).created_at == (requested or end), (case.name, requested)  # the request instant wins over the clock


def _person_challenge(case, patch, at, **options):
    from tests.accounts.login_risk_helpers import ORIGIN, person
    from tests.accounts.mfa_helpers import enrolled
    user = person("r22a-" + uuid4().hex[:10])
    enrolled(user)
    request = NS(headers={"Origin": ORIGIN}, META={"HTTP_ORIGIN": ORIGIN}, path="/", user=user)
    freeze(patch, at)
    return user, request


def mfa_start(invoke, case, patch):
    from django.conf import settings
    from apps.accounts.mfa_sessions import context
    from apps.accounts.models_mfa import MFAChallenge
    from apps.accounts.mfa_challenges import PURPOSE_RISK
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        for purpose, ttl in (("login", settings.MFA_CHALLENGE_TTL_SECONDS), (PURPOSE_RISK, settings.LOGIN_CODE_TTL_SECONDS)):
            user, request = _person_challenge(case, patch, at)
            result = invoke(user, context=context(request, surface="member"), purpose=purpose)
            assert result["expires_in"] == ttl, (case.name, purpose)
            assert MFAChallenge.objects.get(user=user, context__purpose=purpose).expires_at == at + timedelta(seconds=ttl), (case.name, at, purpose)


def mfa_locked(invoke, case, patch):
    from apps.accounts.mfa_challenges import start
    from apps.accounts.mfa_sessions import context
    from apps.accounts.models_mfa import MFAChallenge
    from rest_framework.exceptions import AuthenticationFailed
    end = case.bounds[1]
    user, request = _person_challenge(case, patch, end - 2 * EDGE)
    raw = start(user, context=context(request, surface="member"))["challenge"]
    stamp(MFAChallenge.objects.get(user=user), expires_at=end)
    for at, usable in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        if usable:
            assert invoke(raw, request)[1].pk == user.pk, (case.name, at)
        else:
            with pytest.raises(AuthenticationFailed):
                invoke(raw, request)  # strict: AT expires_at the challenge is dead


def code_resend(invoke, case, patch):
    from apps.accounts.login_code_flow import LoginCodeRefused
    from apps.accounts.mfa_challenges import PURPOSE_RISK, start
    from apps.accounts.mfa_sessions import context
    from apps.accounts.models_mfa import MFAChallenge
    end = case.bounds[1]
    for at, usable in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        user, request = _person_challenge(case, patch, end - 2 * EDGE)
        raw = start(user, context=context(request, surface="member"), purpose=PURPOSE_RISK)["challenge"]
        stamp(MFAChallenge.objects.get(user=user), expires_at=end)
        freeze(patch, at)
        if usable:
            assert invoke(raw, request)["sent"] is True, (case.name, at)
        else:
            with pytest.raises(LoginCodeRefused):
                invoke(raw, request)


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


CASES = dict((
    _case("accounts.views_pii_access", "_status", pii_status),
    _case("accounts.pii_presentation", "_scopes", pii_scopes),
    _case("accounts.security_alert_delivery", "_finish", alert_finish),
    _case("accounts.apple_revocation", "snapshot_credential", apple_snapshot),
    _case("accounts.mfa_challenges", "start", mfa_start),
    _case("accounts.mfa_challenges", "_locked", mfa_locked),
    _case("accounts.login_code_flow", "resend", code_resend),
))
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/accounts/login_code_flow.py::resend",  # accounts.mfa_challenges._locked
)}
MOVED_DATABASE = set(MOVED_CASES) & set(DATABASE_CASES)
DATABASE_CASES = set(DATABASE_CASES) - set(MOVED_CASES)
