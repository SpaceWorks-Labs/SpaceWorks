"""Round 11 round-11 shard 07 (decision 832): walk-in claim codes and the e-mail / phone / login one-time codes.

Every issuer stamps ``expires_at = now + TTL`` with an ELAPSED timedelta (the code never lasts "until a local time"), and every
consumer treats the instant itself as dead. Probe clocks are ``end - 1us`` / ``end`` (``end`` = the New York scenario day's end, an
instant that is not the UTC midnight in any scenario); a fresh persisted tenant per probe (a consumed code cannot be consumed twice):

* ``services_claim.issue_claim_code``  the code lives ``MEMBER_CLAIM_CODE_TTL_SECONDS`` from the issue instant
* ``services_claim.consume_claim_code``  a code issued ``TTL`` before ``end`` redeems at ``end - 1us`` (the session then lasts
  ``MEMBER_CLAIM_SESSION_TTL_SECONDS`` of elapsed time) and is refused AT ``end`` (``expires_at <= now``)
* ``services_claim.revoke_claim_code``  ``revoked_at`` is the revoke instant
* ``claim_tokens._tokens_for_claim``  tokens exist while ``absolute_expires_at > now`` and the session is refused at the instant
* ``services_registration.issue_challenge`` / ``services_phone._issue``  a new code lasts its TTL and a second request is refused
  while ``last_sent_at >= now - RESEND_COOLDOWN`` (inclusive: refused AT the cooldown end, allowed one microsecond later)
* ``login_code_flow.issue``  the stored login code stops working ``LOGIN_CODE_TTL_SECONDS`` after it is sent
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import EDGE, key


def _walk_in(case):
    """A tenant whose member is a credential-free walk-in (the only account a claim code may target)."""
    from apps.makerspaces.models import MakerspaceMembership
    own = tenants(mk_world(case))[0]
    user = own.member
    user.is_walk_in, user.email_verified_at = True, None
    user.set_unusable_password()
    user.save(update_fields=["is_walk_in", "password", "email_verified_at"])
    return own, MakerspaceMembership.objects.get(user=user, makerspace=own.space)


def _issue(own, membership, at, patch):
    from apps.accounts.services_claim import issue_claim_code
    freeze(patch, at)
    return issue_claim_code(actor=own.actor, makerspace_id=own.space.pk, membership_id=membership.pk)


def claim_issue(invoke, case, patch):
    own, membership = _walk_in(case)
    freeze(patch, case.bounds[1])
    issued = invoke(actor=own.actor, makerspace_id=own.space.pk, membership_id=membership.pk)
    assert issued.claim.expires_at == case.bounds[1] + timedelta(seconds=settings.MEMBER_CLAIM_CODE_TTL_SECONDS), case.name


def claim_consume(invoke, case, patch):
    from apps.accounts.services_claim import ClaimCodeError
    end = case.bounds[1]
    ttl = timedelta(seconds=settings.MEMBER_CLAIM_CODE_TTL_SECONDS)
    for shift, redeems in ((-EDGE, True), (timedelta(0), False)):
        own, membership = _walk_in(case)
        issued = _issue(own, membership, end - ttl, patch)  # expires_at == end
        freeze(patch, end + shift)
        try:
            claim = invoke(issued.code, redemption_ip="127.0.0.1", makerspace_id=own.space.pk)
        except ClaimCodeError:
            assert not redeems, (case.name, shift)
        else:
            assert redeems, (case.name, shift)
            assert claim.absolute_expires_at == end + shift + timedelta(seconds=settings.MEMBER_CLAIM_SESSION_TTL_SECONDS)


def claim_revoke(invoke, case, patch):
    own, membership = _walk_in(case)
    issued = _issue(own, membership, case.now, patch)
    freeze(patch, case.bounds[1])
    revoked = invoke(actor=own.actor, makerspace_id=own.space.pk, claim_id=issued.claim.pk)
    assert revoked.revoked_at == case.bounds[1], case.name


def claim_tokens(invoke, case, patch):
    from apps.accounts import claim_tokens as module
    from apps.accounts.models_claim import MemberClaimCode
    end = case.bounds[1]
    for shift, live in ((-EDGE, True), (timedelta(0), False)):
        own, membership = _walk_in(case)
        claim = fill(MemberClaimCode, own.ctx, membership=membership, code_digest=uuid4().hex, expires_at=end,
                     consumed_at=end - timedelta(hours=1), absolute_expires_at=end)
        freeze(patch, end + shift)
        try:
            invoke(claim)
        except module.TokenError:
            assert not live, (case.name, shift)
        else:
            assert live, (case.name, shift)


def _email_world(case):
    own = tenants(mk_world(case))[0]
    own.member.email = f"r11-{uuid4().hex[:10]}@example.test"
    own.member.is_walk_in = False
    own.member.save(update_fields=["email", "is_walk_in"])
    return own


def registration_issue(invoke, case, patch):
    from apps.accounts import services_registration as module
    from apps.accounts.constants import EMAIL_VERIFICATION_RESEND_COOLDOWN, EMAIL_VERIFICATION_TTL
    from apps.accounts.models_email import EmailVerificationChallenge
    end = case.bounds[1]
    for shift, refused in ((-EDGE, True), (timedelta(0), True), (EDGE, False)):
        own = _email_world(case)
        user = own.member
        fill(EmailVerificationChallenge, own.ctx, user=user, email=user.email.strip().lower(), code_digest="x" * 8,
             expires_at=end + timedelta(hours=1), last_sent_at=end - EMAIL_VERIFICATION_RESEND_COOLDOWN)
        freeze(patch, end + shift)
        try:
            row = invoke(user)
        except module.ChallengeCooldown:
            assert refused, (case.name, shift)
        else:
            assert not refused, (case.name, shift)
            assert row.last_sent_at == end + shift and row.expires_at == end + shift + EMAIL_VERIFICATION_TTL, (case.name, shift)


def phone_issue(invoke, case, patch):
    from apps.accounts import services_phone as module
    from apps.accounts.models_phone import PhoneVerificationChallenge
    end = case.bounds[1]
    patch.setattr(module, "send_sms", lambda **kwargs: False)
    for shift, refused in ((-EDGE, True), (timedelta(0), True), (EDGE, False)):
        user = new_user("ph")
        number = "+1415" + str(uuid4().int)[:7]
        fill(PhoneVerificationChallenge, None, user=user, purpose="login", phone_e164=number, code_digest="x" * 8,
             expires_at=end + timedelta(hours=1), last_sent_at=end - module.RESEND_COOLDOWN)
        freeze(patch, end + shift)
        try:
            row, _sent = invoke(user, number, "login")
        except module.ChallengeCooldown:
            assert refused, (case.name, shift)
        else:
            assert not refused, (case.name, shift)
            assert row.last_sent_at == end + shift and row.expires_at == end + shift + module.CHALLENGE_TTL, (case.name, shift)


def login_code(invoke, case, patch):
    from apps.accounts.models_mfa import MFAChallenge
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    challenge = fill(MFAChallenge, own.ctx, user=own.member, token_digest=uuid4().hex, credential_fingerprint="f" * 8,
                     auth_generation="1", mfa_version=uuid4(), context={}, expires_at=end)
    freeze(patch, end)
    invoke(challenge)
    challenge.refresh_from_db()
    assert challenge.expires_at == end + timedelta(seconds=settings.LOGIN_CODE_TTL_SECONDS), case.name


_C, _R, _P, _L = "accounts.services_claim", "accounts.services_registration", "accounts.services_phone", "accounts.login_code_flow"
CASES = {key(module, name): callable_case(key(module, name), exercise) for module, name, exercise in (
    (_C, "issue_claim_code", claim_issue), (_C, "consume_claim_code", claim_consume), (_C, "revoke_claim_code", claim_revoke),
    ("accounts.claim_tokens", "_tokens_for_claim", claim_tokens), (_R, "issue_challenge", registration_issue),
    (_P, "_issue", phone_issue), (_L, "issue", login_code))}
DATABASE_CASES = set(CASES)
