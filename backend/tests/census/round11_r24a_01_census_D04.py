"""Round 24A shard 01 (decisions 627, 760, 898): attempt / invitation / restore-intent lifetimes stamped from the clock.

Every lifetime below is an ELAPSED duration added to ``timezone.now()`` (never a tenant calendar day), so under the frozen clock the stored expiry must equal the clock plus the
duration exactly (a local-day reading would move it by an hour across the spring / fall DST scenarios).

* ``hosting_requests.workflow.create_invitation``  ``invite_expires_at = now + INVITE_TTL`` (14 elapsed days)
* ``github_browser.start_github_attempt`` / ``github_native.start_native_github``  attempt / nonce expires ``OIDC_ATTEMPT_TTL_SECONDS`` after the clock
* ``account_restore_social.start_social``  the restore intent lives 5 elapsed minutes (``expires_in`` 300)
* ``account_restore_social.complete_social``  a proof is live while ``expires_at > now`` (strict) and is consumed either way
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

ORIGIN = "https://census.example.test"


def invitation(invoke, case, patch):
    from apps.hosting_requests import workflow
    patch.setattr(workflow.notifications, "send_invitation", lambda row, raw, name: ("https://x.example.test/i", "sent"))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        world = mk_world(case)
        freeze(patch, at)
        row, _url, _status = invoke(world.actor, makerspace_id=world.space.pk, invitee_email=f"{uuid4().hex[:8]}@example.test")
        assert row.invite_expires_at == at + workflow.INVITE_TTL, (case.name, at)  # 14 elapsed days, not 14 local days


def github_browser(invoke, case, patch):
    from apps.accounts import github_browser as module
    from apps.accounts.models_oidc_browser import OidcBrowserAttempt
    patch.setattr(module, "member_origin_is_registered", lambda origin: True)
    patch.setattr(module, "_valid_redirect", lambda uri, origin: True)
    patch.setattr(module, "request_origin", lambda request: ORIGIN)
    request = NS(user=NS(is_authenticated=False))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        out = invoke(request, NS(github_client_id="cid"), redirect_uri=ORIGIN + "/cb", nonce=uuid4().hex)
        attempt = OidcBrowserAttempt.objects.filter(provider="github").latest("pk")
        assert attempt.expires_at == at + timedelta(seconds=settings.OIDC_ATTEMPT_TTL_SECONDS), (case.name, at)
        assert out["expires_in"] == settings.OIDC_ATTEMPT_TTL_SECONDS


def github_native(invoke, case, patch):
    from apps.accounts import github_native as module
    from apps.accounts.models_social import SocialLoginNonce
    patch.setattr(module, "github_settings", lambda: NS(github_client_id="cid"))
    patch.setattr(module, "native_redirect_uri", lambda: "app://callback")
    from apps.accounts.models_devices import DeviceAttestationChallenge
    anchor = fill(DeviceAttestationChallenge)
    patch.setattr(module, "device_anchor", lambda request, platform, challenge: (None, anchor))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        invoke(NS(), client_platform="android", code_challenge="c" * 43)
        nonce = SocialLoginNonce.objects.filter(provider="github").latest("pk")
        assert nonce.expires_at == at + timedelta(seconds=settings.OIDC_ATTEMPT_TTL_SECONDS), (case.name, at)


def _social_patches(patch):
    from apps.accounts import account_restore_social as module
    patch.setattr(module, "member_origin_is_registered", lambda origin: True)
    patch.setattr(module, "_valid_redirect", lambda uri, origin: True)
    patch.setattr(module, "request_origin", lambda request: ORIGIN)
    patch.setattr(module, "_provider", lambda provider: (None, "https://p.example.test/authorize", "aud"))
    return module


def social_start(invoke, case, patch):
    from apps.accounts.models_account_restore import AccountRestoreIntent
    _social_patches(patch)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        out = invoke(NS(), username="nobody-" + uuid4().hex[:8], provider="google", redirect_uri=ORIGIN + "/cb")
        assert out["expires_in"] == 300
        row = AccountRestoreIntent.objects.latest("pk")
        assert row.expires_at == at + timedelta(minutes=5), (case.name, at)  # elapsed minutes


def social_complete(invoke, case, patch):
    from rest_framework.exceptions import AuthenticationFailed
    from apps.accounts.models import SocialIdentity
    from apps.accounts.models_account_restore import AccountRestoreIntent
    from apps.accounts.reauthentication_intents import _digest
    module = _social_patches(patch)
    end = case.bounds[1]
    for at, live in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        world = mk_world(case)
        sub = "sub-" + uuid4().hex
        SocialIdentity.objects.create(user=world.member, provider="google", provider_sub=sub)
        state, nonce, calls = uuid4().hex, uuid4().hex, []
        row = fill(AccountRestoreIntent, world.ctx, user=world.member, token_digest=_digest(state), provider="google", nonce_digest=_digest(nonce),
                   credential_fingerprint="fp", origin=ORIGIN, delivery="web", expires_at=end)
        patch.setattr(module, "provider_claims", lambda *a, **k: {"sub": sub, "auth_time": 1})
        patch.setattr(module, "freshness", lambda provider, auth_time: True)
        patch.setattr(module, "restore_locked", lambda user, **k: calls.append(user.pk) or "restored")
        freeze(patch, at)
        if live:
            assert invoke(NS(), state=state, nonce=nonce, id_token="t") == "restored" and calls == [world.member.pk], (case.name, at)
        else:
            with __import__("pytest").raises(AuthenticationFailed):
                invoke(NS(), state=state, nonce=nonce, id_token="t")
            assert calls == [], (case.name, at)
        assert AccountRestoreIntent.objects.get(pk=row.pk).consumed_at == at, (case.name, at)  # the proof is spent either way


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("hosting_requests.workflow", "create_invitation", invitation),
    _case("accounts.github_browser", "start_github_attempt", github_browser),
    _case("accounts.github_native", "start_native_github", github_native),
    _case("accounts.account_restore_social", "start_social", social_start),
    _case("accounts.account_restore_social", "complete_social", social_complete),
))
DATABASE_CASES = set(CASES)
