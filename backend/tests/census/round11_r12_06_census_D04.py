"""Round 12 shard 06 (decisions 832, 898): one-time confirmation codes - a code is usable only while ``expires_at > now`` (strict).

``round11_r5_world`` liveness: the challenge stores its ``expires_at`` at the scenario day's END and the REAL confirm function runs at ``end - 1us`` (usable),
``end`` (dead) and ``end + 1us`` (dead); a fresh persisted challenge per probe because a successful confirmation consumes it.

* ``services_registration.confirm_challenge``  the e-mail verification code of the caller's own newest challenge
* ``services_phone._confirm``  the SMS code, resolved by number and compared in constant time
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO, new_user
from tests.census.scenarios_census_D04 import key

CODE = "246810"
HOUR = timedelta(hours=1)


def _email(tenant, value):
    from apps.accounts import services_registration as module
    from apps.accounts.models_email import EmailVerificationChallenge
    user = tenant.member
    user.email, user.is_walk_in = f"r12-{uuid4().hex[:10]}@example.test", False
    user.save(update_fields=["email", "is_walk_in"])
    return fill(EmailVerificationChallenge, tenant.ctx, user=user, email=user.email.strip().lower(), code_digest=module._digest(CODE),
                expires_at=value)


def _phone(tenant, value):
    from apps.accounts import services_phone as module
    from apps.accounts.models_phone import PhoneVerificationChallenge
    number = "+1415" + str(uuid4().int)[:7]
    row = fill(PhoneVerificationChallenge, None, user=new_user("ph"), purpose="login", phone_e164=number,
               code_digest=module._digest(CODE, number), expires_at=value)
    row.number = number
    return row


def _confirm_email(invoke, tenant, at, row):
    from rest_framework.exceptions import ValidationError
    try:
        invoke(row.user, CODE)
    except ValidationError:
        return []
    return [row.pk]


def _confirm_phone(invoke, tenant, at, row):
    from apps.accounts.models_phone import PhoneVerificationChallenge
    return invoke(PhoneVerificationChallenge.objects.filter(pk=row.pk), CODE, row.number, on_failure=lambda challenge: None)


_R, _P = "accounts.services_registration", "accounts.services_phone"
CASES = {
    key(_R, "confirm_challenge"): liveness(key(_R, "confirm_challenge"), ((_email, "live_gt", ZERO),), _confirm_email,
                                           scoped=False, per_probe=True),
    key(_P, "_confirm"): liveness(key(_P, "_confirm"), ((_phone, "live_gt", ZERO),), _confirm_phone, scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
