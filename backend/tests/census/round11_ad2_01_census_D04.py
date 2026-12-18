"""Round 11, lane ``ad2``, shard 1: accounts - challenge, nonce, ceremony, session and network-memory windows.

One persisted row carries the stored instant; the REAL function decides at ``end - 1us``, ``end`` and ``end + 1us``
(NY next local midnight). The contract everywhere: live strictly BEFORE the instant, dead AT and after (``expires_at >
now``), a stamp equals the frozen instant exactly, and an elapsed retention window is wall-clock seconds so DST inside
the span never moves it. Expected values are literals. All entries are ``DATABASE_CASES``.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings

from tests.census.round11_ad2_world_census_D04 import (
    DAY, EDGE, ORIGIN, edges, freeze, mk_world, password_envelope, register, seed_world, stamp, web_request,
)
from apps.accounts.constants import PASSWORD_RESET_MAX_ATTEMPTS


def ceremony_consume(case, patch):
    from apps.accounts.models import WebAuthnCeremony
    from apps.accounts.passkeys import ceremonies

    end = case.bounds[1]
    for at, ok in zip(edges(case), (True, False, False), strict=True):
        row = WebAuthnCeremony.objects.create(purpose="login", challenge=uuid4().hex, rp_id="census.test",
                                              origin=ORIGIN, created_at=end - DAY, expires_at=end)
        freeze(patch, at)
        yield (row.pk, "login"), {"origin": ORIGIN}, (True if ok else ceremonies.PasskeyFailed), \
            lambda result: result.pk == row.pk
        if ok:  # consumed on first use: a replay inside the window is refused too
            assert WebAuthnCeremony.objects.get(pk=row.pk).consumed_at == at
            yield (row.pk, "login"), {"origin": ORIGIN}, ceremonies.PasskeyFailed, None
    other = WebAuthnCeremony.objects.create(purpose="login", challenge=uuid4().hex, rp_id="census.test",
                                            origin=ORIGIN, created_at=end - DAY, expires_at=end + DAY)
    freeze(patch, end - EDGE)
    yield (other.pk, "login"), {"origin": "https://elsewhere.test"}, ceremonies.PasskeyFailed, None


def ceremony_create(case, patch):
    from apps.accounts.login_security_contract import CEREMONY_TTL
    from apps.accounts.passkeys import ceremonies

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        yield ("login",), {"origin": ORIGIN, "rp_id": "census.test"}, (at, at + CEREMONY_TTL), \
            lambda row: (row.created_at, row.expires_at)
    assert ceremonies.WebAuthnCeremony.objects.filter(purpose="login").count() == 3


def oidc_row(state, nonce, expires_at, provider="google"):
    from apps.accounts.models import OidcBrowserAttempt
    from apps.accounts.oidc_browser_attempts import _digest, nonce_digest

    return OidcBrowserAttempt.objects.create(
        provider=provider, state_digest=_digest("state", state), nonce_digest=nonce_digest(nonce),
        code_verifier="v", redirect_uri=ORIGIN + "/cb", origin=ORIGIN, expires_at=expires_at)


def oidc_consume(case, patch):
    from apps.accounts.models import OidcBrowserAttempt
    from apps.accounts.oidc_browser_attempts import OidcAttemptRejected

    end = case.bounds[1]
    for at, ok in zip(edges(case), (True, False, False), strict=True):
        tag = uuid4().hex[:8]
        row = oidc_row("s" + tag, "n" + tag, end)
        freeze(patch, at)
        yield (web_request(),), {"state": "s" + tag, "nonce": "n" + tag}, \
            (True if ok else OidcAttemptRejected), lambda result: result.pk == row.pk
        # An attempt is burned by a refused try too (replay-proof), at the frozen instant.
        assert OidcBrowserAttempt.objects.get(pk=row.pk).consumed_at == at
    tag = uuid4().hex[:8]
    oidc_row("s" + tag, "n" + tag, end + DAY, provider="apple")
    yield (web_request(),), {"state": "s" + tag, "nonce": "n" + tag, "provider": "google"}, OidcAttemptRejected, None


def oidc_start(case, patch):
    from apps.accounts import oidc_browser_attempts as module
    from apps.accounts.models import OidcBrowserAttempt

    patch.setattr(module, "member_origin_is_registered", lambda origin: True)
    provider = NS(provider_key="google", client_id="census-client")
    document = {"authorization_endpoint": "https://idp.example.test/authorize"}
    for at in edges(case):
        freeze(patch, at)
        yield (web_request(), provider, document), {"redirect_uri": ORIGIN + "/callback"}, \
            at + timedelta(seconds=settings.OIDC_ATTEMPT_TTL_SECONDS), \
            lambda started: OidcBrowserAttempt.objects.get(state_digest=module._digest("state", started.state)).expires_at


def purge_world(case):
    from apps.accounts.models import AccountRestoreIntent, EmailVerificationChallenge
    from apps.accounts.services_challenge_purge import RETENTION

    world, end = seed_world(case.now), case.bounds[1]
    cutoff = end - RETENTION  # ELAPSED 30 days: the NY wall-clock day never shifts it
    for age, digest in ((cutoff, "keep"), (cutoff - EDGE, "drop")):
        AccountRestoreIntent.objects.create(user=world.actor, token_digest=digest + uuid4().hex[:8],
                                            credential_fingerprint="f", provider="google", nonce_digest="n",
                                            origin=ORIGIN, redirect_uri=ORIGIN + "/r", expires_at=age)
        row = EmailVerificationChallenge.objects.create(user=world.actor, email=digest + "@example.test",
                                                        code_digest="c", expires_at=end + DAY, consumed_at=cutoff)
        stamp(row, created_at=age)
    live = EmailVerificationChallenge.objects.create(user=world.actor, email="live@example.test", code_digest="c",
                                                     expires_at=end + DAY)
    stamp(live, created_at=cutoff - DAY)  # old but LIVE: never purged whatever its age
    return world, end


def purge_spent(case, patch):
    from apps.accounts.models import AccountRestoreIntent, EmailVerificationChallenge

    _, end = purge_world(case)
    freeze(patch, end)
    counts = ("accounts.AccountRestoreIntent", "accounts.EmailVerificationChallenge")
    yield (), {}, (1, 1), lambda deleted: tuple(deleted[label] for label in counts)
    assert AccountRestoreIntent.objects.filter(token_digest__startswith="keep").count() == 1
    assert AccountRestoreIntent.objects.filter(token_digest__startswith="drop").count() == 0
    assert sorted(EmailVerificationChallenge.objects.values_list("email", flat=True)) == \
        ["keep@example.test", "live@example.test"]


def spent_predicate(case, patch):
    from apps.accounts.models import EmailVerificationChallenge

    world, end = seed_world(case.now), case.bounds[1]
    EmailVerificationChallenge.objects.create(user=world.actor, email="timed@example.test", code_digest="c",
                                              expires_at=end)
    EmailVerificationChallenge.objects.create(user=world.actor, email="used@example.test", code_digest="c",
                                              expires_at=end + DAY, consumed_at=case.bounds[0])
    for at, spent in zip(edges(case), (1, 1, 2), strict=True):  # expires_at < now is strict; a used row is always spent
        yield (at,), {}, spent, lambda q: EmailVerificationChallenge.objects.filter(q).count()


def lease_sweep(case, patch):
    from apps.accounts.models import PasswordResetEnvelope, PasswordResetEnvelopeStatus

    end = case.bounds[1]
    for at, changed in zip(edges(case), (0, 1, 1), strict=True):
        row = password_envelope(PasswordResetEnvelopeStatus.DELIVERING, claim_expires_at=end, claimed_at=case.bounds[0])
        yield (), {"now": at}, changed, None
        stored = PasswordResetEnvelope.objects.get(pk=row.pk)
        # A lapsed lease is fenced terminally (never re-sent) and stamped at the injected instant.
        assert (stored.status, stored.terminal_at) == ((PasswordResetEnvelopeStatus.DELIVERY_UNKNOWN, at) if changed
                                                       else (PasswordResetEnvelopeStatus.DELIVERING, None))
        PasswordResetEnvelope.objects.all().delete()


def issued_sweep(case, patch):
    from apps.accounts.models import PasswordResetEnvelope, PasswordResetEnvelopeStatus

    end = case.bounds[1]
    for at, changed in zip(edges(case), (0, 1, 1), strict=True):
        row = password_envelope(PasswordResetEnvelopeStatus.ISSUED, expires_at=end)
        yield (), {"now": at}, changed, None
        stored = PasswordResetEnvelope.objects.get(pk=row.pk)
        assert (stored.status, stored.terminal_at) == ((PasswordResetEnvelopeStatus.DISCARDED, at) if changed
                                                       else (PasswordResetEnvelopeStatus.ISSUED, None))
        PasswordResetEnvelope.objects.all().delete()
    exhausted = password_envelope(PasswordResetEnvelopeStatus.ISSUED, expires_at=end + DAY, attempts=PASSWORD_RESET_MAX_ATTEMPTS)
    yield (), {"now": end - EDGE}, 1, None  # an attempt-exhausted challenge goes at once, whatever its expiry
    assert PasswordResetEnvelope.objects.get(pk=exhausted.pk).status == PasswordResetEnvelopeStatus.DISCARDED


def claim_codes(case, patch):
    from apps.accounts import rbac
    from apps.accounts.models import MemberClaimCode

    world, end = fill_member(case)
    patch.setattr(rbac, "makerspaces_for_action", lambda *args, **kwargs: rbac.ALL)
    code = MemberClaimCode.objects.create(membership=world.membership, issued_by=world.actor, code_digest="live-" + uuid4().hex,
                                          expires_at=end)
    MemberClaimCode.objects.create(membership=world.membership, code_digest="used-" + uuid4().hex, expires_at=end + DAY,
                                   consumed_at=case.bounds[0])
    MemberClaimCode.objects.create(membership=world.membership, code_digest="gone-" + uuid4().hex, expires_at=end + DAY,
                                   revoked_at=case.bounds[0])
    for at, want in zip(edges(case), ([code.pk], [], []), strict=True):
        freeze(patch, at)
        yield (), {"actor": world.actor, "makerspace_id": world.space.pk}, want, lambda rows: [c.pk for c in rows]


def fill_member(case):
    from apps.makerspaces.models import MakerspaceMembership

    mk = mk_world(case)
    return NS(space=mk.space, actor=mk.actor, membership=MakerspaceMembership.objects.get(pk=mk.term.membership_id)), \
        case.bounds[1]


def social_row(raw, expires_at):
    from apps.accounts.models import SocialLoginNonce
    from apps.accounts.social_nonces import nonce_digest

    return SocialLoginNonce.objects.create(provider="google", surface="member", delivery="web", client_platform="web",
                                           nonce_digest=nonce_digest(raw), origin=ORIGIN, expires_at=expires_at)


def social_consume(case, patch):
    from apps.accounts.models import SocialLoginNonce
    from apps.accounts.social_nonces import SocialNonceRejected

    end = case.bounds[1]
    kwargs = {"provider": "google", "surface": "member", "delivery": "web", "client_platform": "web"}
    for at, ok in zip(edges(case), (True, False, False), strict=True):
        raw = "census-" + uuid4().hex[:10]
        row = social_row(raw, end)
        freeze(patch, at)
        yield (web_request(),), {"raw": raw, **kwargs}, (True if ok else SocialNonceRejected), \
            lambda result: result[0].pk == row.pk and result[1] is None
        assert SocialLoginNonce.objects.get(pk=row.pk).consumed_at == at  # burned before verification, even if refused
    raw = "census-" + uuid4().hex[:10]
    social_row(raw, end + DAY)
    yield (web_request("https://evil.test"),), {"raw": raw, **kwargs}, SocialNonceRejected, None


def social_create(case, patch):
    from apps.accounts import social_nonces as module
    from apps.accounts.models import SocialLoginNonce

    patch.setattr(module, "provider_settings", lambda provider, platform: (None, "census-audience"))
    patch.setattr(module, "member_origin_is_registered", lambda origin: True)
    for at in edges(case):
        freeze(patch, at)
        yield (web_request(),), {"provider": "google", "surface": "member", "delivery": "web",
                                 "client_platform": "web"}, at + timedelta(seconds=settings.SOCIAL_AUTH_NONCE_TTL_SECONDS), \
            lambda raw: SocialLoginNonce.objects.get(nonce_digest=module.nonce_digest(raw)).expires_at


TABLE = (
    ("accounts.passkeys.ceremonies", "consume", ceremony_consume),
    ("accounts.passkeys.ceremonies", "_create", ceremony_create),
    ("accounts.oidc_browser_attempts", "consume_attempt", oidc_consume),
    ("accounts.oidc_browser_attempts", "start_attempt", oidc_start),
    ("accounts.services_challenge_purge", "purge_spent_challenges", purge_spent),
    ("accounts.services_challenge_purge", "_spent", spent_predicate),
    ("accounts.services_password_reset_maintenance", "expire_delivery_leases", lease_sweep),
    ("accounts.services_password_reset_maintenance", "discard_expired_issued", issued_sweep),
    ("accounts.services_claim", "active_claim_codes", claim_codes),
    ("accounts.social_nonces", "consume_social_nonce", social_consume),
    ("accounts.social_nonces", "create_social_nonce", social_create),
)
CASES = register(TABLE)
DATABASE_CASES = set(CASES)
