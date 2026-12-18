"""Round 24A shard 13 (decisions 627, 760, 898): member account lifecycle deadlines.

* ``account_purge.purge_account``              a departed account is purged only once ``deletion_purge_after <= now`` (INCLUSIVE: due AT the instant); one microsecond earlier nothing
                                               is stamped and the purge start is the frozen clock
* ``services_phone_login.confirm_login_challenge``  a texted sign-in code works while ``expires_at > now`` (strict)
* ``services_registration.register_member``    a new signup is stamped ``self_registered_at = now``; a stale UNVERIFIED signup is released for re-registration once
                                               ``self_registered_at <= now - SELF_REGISTRATION_HOLD_TTL`` (inclusive, ELAPSED time), one microsecond younger it is kept
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def purge(invoke, case, patch):
    from apps.accounts.models import User
    from apps.makerspaces.secrets import encrypt_value
    from tests.accounts.test_support_m1d import account
    end = case.bounds[1]
    patch.setattr(settings, "ACCOUNT_DELETION_RETENTION_DAYS", 90, raising=False)
    for at, due in ((end - EDGE, False), (end, True)):
        user = account()
        user.is_active = False
        user.set_unusable_password()
        user.deletion_requested_at = end - timedelta(days=90)
        user.deletion_purge_after = end
        user.deletion_email_ciphertext = encrypt_value(user.email)
        user.save()
        freeze(patch, at)
        counts = {"purged": 0, "skipped": 0, "failed": 0}
        invoke(user.pk, counts)
        started = User.objects.get(pk=user.pk).purge_started_at
        assert (started == at) if due else (started is None), (case.name, at, started)  # due AT the purge instant, never a local day
        assert counts["failed"] == 0, (case.name, at, counts)


def phone_confirm(invoke, case, patch):
    from apps.accounts.models import User
    from apps.accounts.models_phone import PhoneVerificationChallenge
    from apps.accounts.services_phone_login import start_login
    from apps.integrations.models_sms import PlatformSmsSettings
    from tests.accounts.test_phone_auth_p8 import code_from
    from tests.accounts.test_support_m1d import account
    row = PlatformSmsSettings.objects.update_or_create(pk=1, defaults={"is_enabled": True, "provider": "twilio", "account_sid": "AC_test", "from_number": "+15005550006"})[0]
    row.set_auth_token("token-test")
    row.save()
    sent = []
    patch.setattr("apps.accounts.services_phone.send_sms", lambda *, to, body: sent.append({"to": to, "body": body}) or True)
    end = case.bounds[1]
    for (at, live), number in zip(((end - EDGE, True), (end, False)), ("+14155552671", "+14155559999"), strict=True):
        user = account()
        user.email, user.phone_e164 = "", number
        user.save()
        User.objects.filter(pk=user.pk).update(phone_verified_at=timezone.now())
        start_login(number)
        stamp(PhoneVerificationChallenge.objects.get(user=user), expires_at=end)
        freeze(patch, at)
        if live:
            assert invoke(number, code_from(sent), delivery="web")[0].pk == user.pk, (case.name, at)
        else:
            with pytest.raises(serializers.ValidationError):
                invoke(number, code_from(sent), delivery="web")


def register(invoke, case, patch):
    from apps.accounts import services_registration as module
    from apps.accounts.models import User
    from apps.accounts.services_registration_release import SELF_REGISTRATION_HOLD_TTL
    patch.setattr(module, "validate_password", lambda password: None)
    patch.setattr(module, "issue_challenge", lambda user, handle: None)
    end = case.bounds[1]
    freeze(patch, end)
    fresh = invoke("Census", f"{uuid4().hex[:10]}@example.test", "", "Zq7!vN2$wR9#pL5x-census")
    assert fresh.self_registered_at == end, case.name  # the signup stamp is the clock instant
    for lag, released in ((SELF_REGISTRATION_HOLD_TTL, True), (SELF_REGISTRATION_HOLD_TTL - EDGE, False)):
        email = f"{uuid4().hex[:10]}@example.test"
        old = User.objects.create_user(username="old-" + uuid4().hex[:12], email=email, self_registered_at=end - lag)
        stamp(old, self_registered_at=end - lag)
        user = invoke("Census", email, "", "Zq7!vN2$wR9#pL5x-census")
        assert (user.pk != old.pk) is released, (case.name, lag)  # inclusive: exactly the hold window old is released


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.account_purge", "purge_account", purge),
    _case("accounts.services_phone_login", "confirm_login_challenge", phone_confirm),
    _case("accounts.services_registration", "register_member", register),
))
DATABASE_CASES = set(CASES)
