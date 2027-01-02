"""Round 22A shard 09 (decisions 627, 760, 898): re-authentication proofs and intents, staff invitation expiry, Apple revocation retention.

Proof windows are ELAPSED durations or stored instants (5 / 15 minute provider and email proofs, 5 / 10 / 15 minute intents, 30 s TOTP steps, 80 day Apple retention, an N day invitation), never a tenant day, so
each proof is the exact microsecond rule on a persisted verified session of a person in a New York space.

* ``reauthentication.require_enrollment_proof``  a social proof is fresh while ``now - 5 min <= verified_at <= now`` and an email proof ``15 min`` (both ends INCLUSIVE; a proof from the future is refused)
* ``reauthentication.stamp``                     the chosen proof column is the clock
* ``reauthentication.verify``                    the TOTP step window is 30 elapsed seconds; a verified step stamps ``auth_time`` with the clock
* ``reauthentication_intents._new / _checked``   an intent lives 15 min (enrollment email), else 5 min, or the given ttl; it is usable while ``expires_at > now`` (strict)
* ``reauthentication_factors.start_factor / confirm_factor``  the factor challenge lives 5 min (TOTP) and confirms while ``expires_at > now`` (strict)
* ``services_staff_invitations._create``         an invitation expires ``N`` elapsed days after the clock
* ``apple_revocation.revoke_one``                a revocation request is dropped once ``now >= created_at + 80 d`` (inclusive); a failed attempt backs off ``5 * 2 ** attempts`` minutes
"""
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze, reauth_world, step_probes
from tests.census.scenarios_census_D04 import key

FIVE, FIFTEEN = timedelta(minutes=5), timedelta(minutes=15)


def _k(module, name):
    return key(module, name)


def _session(request):
    from apps.accounts.models_reauthentication import ReauthenticationSession
    return ReauthenticationSession.objects.get(session_id=request.auth["sid"])


def enrollment_proof(invoke, case, patch):
    from rest_framework.exceptions import PermissionDenied
    end = case.bounds[1]
    for column, window in (("social_verified_at", FIVE), ("enrollment_confirmed_at", FIFTEEN)):
        for stored, at, fresh in ((end - window, end - EDGE, True), (end - window, end, True), (end - window, end + EDGE, False), (end, end - EDGE, False), (end, end, True)):
            request, _, _ = reauth_world(patch)
            stamp(_session(request), **{column: stored})
            freeze(patch, at)
            if fresh:
                invoke(request)
            else:
                with pytest.raises(PermissionDenied):
                    invoke(request)  # older than the window, or stamped in the future


def stamp_case(invoke, case, patch):
    end = case.bounds[1]
    for field in ("auth_time", "social_verified_at", "enrollment_confirmed_at"):
        request, _, _ = reauth_world(patch)
        freeze(patch, end)
        invoke(request, field=field)
        assert getattr(_session(request), field) == end, (case.name, field)


def verify_case(invoke, case, patch):
    from apps.accounts.mfa_crypto import totp
    from rest_framework.exceptions import AuthenticationFailed
    from tests.accounts.login_risk_helpers import PASSWORD
    t0, clocks = step_probes(case)
    edge_step = int(t0.timestamp() // 30)
    for at, accepted in zip(clocks, (False, True), strict=True):
        request, user, secret = reauth_world(patch, totp=True)
        freeze(patch, at)
        code = totp(secret, edge_step + 1)  # one step ahead of the clock before the step edge, current after it
        if accepted:
            assert invoke(request, password=PASSWORD, code=code)["expires_in"] == 600, (case.name, at)
            assert _session(request).auth_time == at, (case.name, at)
        else:
            with pytest.raises(AuthenticationFailed):
                invoke(request, password=PASSWORD, code=code)


def new_intent(invoke, case, patch):
    from apps.accounts.models_mfa import MFAChallenge
    end = case.bounds[1]
    for at in (end - EDGE, end):
        for purpose, ttl, expected in (("enrollment_email", None, FIFTEEN), ("census_other", None, FIVE), ("census_other", timedelta(minutes=2), timedelta(minutes=2))):
            request, _, _ = reauth_world(patch)
            freeze(patch, at)
            _, challenge = invoke(request, purpose, ttl=ttl)
            assert MFAChallenge.objects.get(pk=challenge.pk).expires_at == at + expected, (case.name, purpose, at)


def checked_intent(invoke, case, patch):
    from rest_framework.exceptions import AuthenticationFailed
    from apps.accounts.reauthentication_intents import _new
    end = case.bounds[1]
    request, _, _ = reauth_world(patch)
    freeze(patch, end - 2 * EDGE)
    raw, challenge = _new(request, "census_purpose")
    stamp(challenge, expires_at=end)
    for at, usable in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        if usable:
            assert invoke(request, raw, "census_purpose").pk == challenge.pk, (case.name, at)
        else:
            with pytest.raises(AuthenticationFailed):
                invoke(request, raw, "census_purpose")  # strict: AT expires_at the intent is dead


def _social(user):
    """A linked GitHub identity with a subject unique per person (``uniq_social_provider_sub``); returns the subject."""
    from apps.accounts.models_social import SocialIdentity
    subject = "sub-" + uuid4().hex[:12]
    fill(SocialIdentity, {}, user=user, provider="github", provider_sub=subject)
    return subject


def start_factor(invoke, case, patch):
    from apps.accounts.models_mfa import MFAChallenge
    from apps.accounts.reauthentication_intents import _new
    end = case.bounds[1]
    for at in (end - EDGE, end):
        request, user, _ = reauth_world(patch, totp=True)
        subject = _social(user)
        freeze(patch, at)
        _, parent = _new(request, "social_reauth", provider="github")
        assert invoke(request, parent, subject)["expires_in"] == 300, case.name
        child = MFAChallenge.objects.get(user=user, context__purpose="social_reauth_factor")
        assert child.expires_at == at + FIVE, (case.name, at)  # a TOTP factor challenge lasts 5 elapsed minutes


def confirm_factor(invoke, case, patch):
    from apps.accounts.mfa_crypto import totp
    from apps.accounts.models_mfa import MFAChallenge, UserMFA
    from apps.accounts.reauthentication_intents import _new
    from rest_framework.exceptions import AuthenticationFailed
    end = case.bounds[1]
    for at, usable in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        request, user, secret = reauth_world(patch, totp=True)
        subject = _social(user)
        freeze(patch, end - 2 * EDGE)
        raw, challenge = _new(request, "social_reauth_factor", provider="github", ttl=FIVE,
                              context={"parent_id": 0, "subject": subject, "method": "totp", "email": user.email, "phone": user.phone_e164})
        stamp(challenge, expires_at=end)
        UserMFA.objects.filter(user=user).update(last_step=-1)
        freeze(patch, at)
        code = totp(secret, int(at.timestamp() // 30))
        if usable:
            assert invoke(request, token=raw, code=code)["verified"] is True, (case.name, at)
            assert MFAChallenge.objects.get(pk=challenge.pk).consumed_at == at, (case.name, at)
        else:
            with pytest.raises(AuthenticationFailed):
                invoke(request, token=raw, code=code)


def staff_invitation(invoke, case, patch):
    from apps.accounts.models_staff_invitations import StaffInvitation
    from apps.makerspaces.models import MakerspaceRole
    world = mk_world(case)
    role = MakerspaceRole.objects.filter(makerspace=world.space).first()
    end = case.bounds[1]
    for at in (end - EDGE, end):
        freeze(patch, at)
        for days in (1, 7, 30):
            row, _ = invoke(world.actor, world.space, f"r22a-{uuid4().hex[:8]}@example.test", [role], [], days)
            assert StaffInvitation.objects.get(pk=row.pk).expires_at == at + timedelta(days=days), (case.name, at, days)  # elapsed days


def apple_revoke(invoke, case, patch):
    from apps.accounts import apple_revocation
    from apps.accounts.models_account_purge import AppleRevocation
    from apps.makerspaces.secrets import encrypt_value
    end = case.bounds[1]
    patch.setattr(apple_revocation, "client_secret", lambda client_id: "secret")
    patch.setattr(apple_revocation, "apple_post", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("apple down")))
    for at, expired in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        world = mk_world(case)
        row = fill(AppleRevocation, {}, user=world.member, client_id="r22a-" + uuid4().hex[:8], token_ciphertext=encrypt_value("tok"), created_at=end - timedelta(days=80))
        freeze(patch, at)
        invoke(row.pk)
        row = AppleRevocation.objects.get(pk=row.pk)
        if expired:
            assert (row.done_at, row.last_error, row.token_ciphertext) == (at, "retention_deadline", ""), (case.name, at)  # inclusive: exactly 80 days old is dropped
        else:
            assert row.done_at is None and row.attempts == 1, (case.name, at)
            assert row.next_attempt_at == at + timedelta(minutes=10), (case.name, at)  # 5 * 2 ** 1 elapsed minutes


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


CASES = dict((
    _case("accounts.reauthentication", "require_enrollment_proof", enrollment_proof),
    _case("accounts.reauthentication", "stamp", stamp_case),
    _case("accounts.reauthentication", "verify", verify_case),
    _case("accounts.reauthentication_intents", "_new", new_intent),
    _case("accounts.reauthentication_intents", "_checked", checked_intent),
    _case("accounts.reauthentication_factors", "start_factor", start_factor),
    _case("accounts.reauthentication_factors", "confirm_factor", confirm_factor),
    _case("accounts.services_staff_invitations", "_create", staff_invitation),
    _case("accounts.apple_revocation", "revoke_one", apple_revoke),
))
DATABASE_CASES = set(CASES)
