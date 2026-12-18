"""Round 22A shard 22 (decisions 627, 760, 898): staff invitation acceptance codes.

Both windows are ELAPSED durations (a 10 minute code, a 60 s resend cooldown), never a tenant day, so each proof is the exact microsecond rule on persisted challenges between a signed-in person and a staff
invitation addressed to them.

* ``staff_invitation_acceptance._challenge``  a code lives ``TTL`` (10 min) and a new one is refused while the last was sent within ``COOLDOWN`` (60 s, inclusive)
* ``staff_invitation_acceptance._complete``   a code is checked only while ``expires_at > now`` (strict): a live code counts a failed attempt against the challenge, an expired one is not even found
"""
from uuid import uuid4

import pytest
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def _world(patch):
    """``(user, raw_token, slug)``: a person and an open invitation to their address; the emailed code is always ``123456``."""
    from apps.accounts.mfa_challenges import digest
    from apps.accounts.models_staff_invitations import StaffInvitation
    from apps.makerspaces.models import MakerspaceRole
    from apps.makerspaces.secrets import encrypt_value
    from tests.accounts.login_risk_helpers import person
    patch.setattr("apps.accounts.login_codes.new_code", lambda: "123456")
    return person, StaffInvitation, MakerspaceRole, digest, encrypt_value


def _invitation(case, patch):
    person, StaffInvitation, MakerspaceRole, digest, encrypt_value = _world(patch)
    world = mk_world(case)
    user = person("r22a-" + uuid4().hex[:10])
    token = "r22a-" + uuid4().hex
    role = MakerspaceRole.objects.filter(makerspace=world.space).first()
    fill(StaffInvitation, world.ctx, makerspace=world.space, role=role, created_by=world.actor, email_ciphertext=encrypt_value(user.email), token_digest=digest(token),
         expires_at=case.bounds[1] + (case.bounds[1] - case.bounds[0]) * 30)
    return user, token, world.space.slug


def challenge(invoke, case, patch):
    from apps.accounts.models import EmailVerificationChallenge
    from apps.accounts.staff_invitation_acceptance import COOLDOWN, TTL
    end = case.bounds[1]
    user, token, slug = _invitation(case, patch)
    for at in (end - EDGE, end):
        freeze(patch, at)
        EmailVerificationChallenge.objects.filter(user=user).delete()
        assert invoke(user, token, slug)["challenge_required"] is True, case.name
        assert EmailVerificationChallenge.objects.get(user=user, consumed_at__isnull=True).expires_at == at + TTL, (case.name, at)  # elapsed 10 minutes
    for at, refused in zip((end - EDGE, end, end + EDGE), (True, True, False), strict=True):
        user, token, slug = _invitation(case, patch)
        freeze(patch, end - COOLDOWN)
        invoke(user, token, slug)
        freeze(patch, at)
        if refused:
            with pytest.raises(ValidationError):
                invoke(user, token, slug)  # inclusive: exactly the cooldown later is still refused
        else:
            assert invoke(user, token, slug)["challenge_required"] is True, (case.name, at)


def complete(invoke, case, patch):
    from apps.accounts.models import EmailVerificationChallenge
    from apps.accounts.staff_invitation_acceptance import TTL, _challenge
    end = case.bounds[1]
    for at, live in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        user, token, slug = _invitation(case, patch)
        freeze(patch, end - TTL)
        _challenge(user, token, slug)  # the code expires exactly at ``end``
        freeze(patch, at)
        with pytest.raises(ValidationError):
            invoke(user, token, slug, "000000")  # a wrong code is refused either way
        row = EmailVerificationChallenge.objects.get(user=user)
        assert row.failed_attempts == (1 if live else 0), (case.name, at)  # an expired code is not even checked


def _case(name, run):
    operation = key("accounts.staff_invitation_acceptance", name)
    return operation, callable_case(operation, run)


CASES = dict((_case("_challenge", challenge), _case("_complete", complete)))
DATABASE_CASES = set(CASES)
