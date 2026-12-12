"""Round 22A shard 15 (decisions 627, 760, 898): password reset codes.

The reset code life, the claim lease and the resend cooldown are ELAPSED durations (10 min, 5 min, 60 s), never a tenant day, so each proof is the exact microsecond rule on persisted envelopes of a person
(``tests.accounts.password_reset_helpers.issue_otp`` drives the real envelope state machine).

* ``services_password_reset.request_password_reset``  a request within ``RESEND_COOLDOWN`` of the issued code's request is refused (strict: exactly 60 s later it re-enters)
* ``services_password_reset_drain.prepare_delivery``  the issued code expires ``CHALLENGE_TTL`` after the issue clock and the claim lease lasts ``CLAIM_LEASE``
* ``services_password_reset_confirmation.confirm_password_reset``  a code is accepted while ``expires_at > now`` (strict)
"""
from uuid import uuid4

import pytest
from rest_framework import serializers

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22a_world_census_D04 import EDGE
from tests.census.scenarios_census_D04 import key

PASSWORD = "Zq7!vN2$wR9#pL5x-census"


def _person():
    from tests.accounts.login_risk_helpers import person
    return person("r22a-" + uuid4().hex[:10])


def request_case(invoke, case, patch):
    from apps.accounts.services_password_reset import RESEND_COOLDOWN, PasswordResetCooldown
    end = case.bounds[1]
    for at, refused in zip((end + RESEND_COOLDOWN - EDGE, end + RESEND_COOLDOWN), (True, False), strict=True):
        from tests.accounts.password_reset_helpers import issue_otp
        user = _person()
        issue_otp(user, patch, now=end)  # an ISSUED envelope is the re-entrant state; a pending one is a silent no-op
        if refused:
            with pytest.raises(PasswordResetCooldown):
                invoke(user.email, now=at)
        else:
            assert invoke(user.email, now=at) is not None, (case.name, at)  # strict: exactly the cooldown later it re-enters


def prepare_case(invoke, case, patch):
    from apps.accounts.models_password_reset import PasswordResetEnvelope
    from apps.accounts.services_password_reset import request_password_reset
    from apps.accounts.services_password_reset_drain import CHALLENGE_TTL, CLAIM_LEASE, claim_pending_envelopes
    patch.setattr("apps.accounts.services_password_reset_drain.email_enabled", lambda: True)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        user = _person()
        request_password_reset(user.email, now=at)
        claim = claim_pending_envelopes(owner="r22a", now=at)[0]
        assert invoke(claim, now=at) is not None, case.name
        envelope = PasswordResetEnvelope.objects.get(pk=claim.envelope_id)
        assert (envelope.expires_at, envelope.claim_expires_at) == (at + CHALLENGE_TTL, at + CLAIM_LEASE), (case.name, at)  # elapsed minutes


def confirm_case(invoke, case, patch):
    from apps.accounts.services_password_reset_drain import CHALLENGE_TTL
    from tests.accounts.password_reset_helpers import issue_otp
    end = case.bounds[1]
    for at, accepted in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        user = _person()
        code = issue_otp(user, patch, now=end - CHALLENGE_TTL)  # the code expires exactly at ``end``
        if accepted:
            assert invoke(user.email, code, PASSWORD, now=at).pk == user.pk, (case.name, at)
        else:
            with pytest.raises(serializers.ValidationError):
                invoke(user.email, code, PASSWORD, now=at)  # strict: AT expires_at the code is dead


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.services_password_reset", "request_password_reset", request_case),
    _case("accounts.services_password_reset_drain", "prepare_delivery", prepare_case),
    _case("accounts.services_password_reset_confirmation", "confirm_password_reset", confirm_case),
))
DATABASE_CASES = set(CASES)
