"""Round 24A shard 11 (decisions 627, 760, 898): archived-account restore proofs (email and phone).

The restore proof is an ELAPSED-time code: it is accepted while ``expires_at > now`` (strict) and the instant itself is already expired. Each proof archives a real member (the real
deletion service), issues the real code, moves the stored deadline to the scenario's local-midnight instant ``end`` and runs the real confirmation at ``end - 1us`` and ``end``.

* ``account_restore_email.confirm_email``   the emailed code restores at ``end - 1us`` and is refused (``Invalid or expired restore proof``) AT ``end``
* ``account_restore_phone.confirm_phone``   the texted code restores at ``end - 1us`` and is refused AT ``end``
"""
import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

NUMBERS = ("+14155552671", "+14155559999")


def _config(patch):
    from django.core.cache import cache
    from apps.accounts import services_password_reset_drain as drain
    cache.clear()
    patch.setattr(settings, "ACCOUNT_DELETION_RETENTION_DAYS", 90, raising=False)
    patch.setattr(drain, "email_enabled", lambda: True)
    patch.setattr("apps.accounts.views_password.email_enabled", lambda: True)
    patch.setattr("apps.accounts.apple_revocation._enqueue", lambda pk: None)


def confirm_email(invoke, case, patch):
    from apps.accounts.models import PasswordResetEnvelope
    from tests.accounts.restore_helpers_m1d import PASSWORD, archive, email_proof
    _config(patch)
    end = case.bounds[1]
    for at, accepted in ((end - EDGE, True), (end, False)):
        user = archive()
        token = email_proof(user)
        stamp(PasswordResetEnvelope.objects.get(user=user), expires_at=end)
        freeze(patch, at)
        if accepted:
            invoke(user.email, token, PASSWORD)
            user.refresh_from_db()
            assert user.is_active and user.deletion_requested_at is None, (case.name, at)
        else:
            with pytest.raises(ValidationError):
                invoke(user.email, token, PASSWORD)
            user.refresh_from_db()
            assert not user.is_active, (case.name, at)  # strict: the deadline instant is already expired


def confirm_phone(invoke, case, patch):
    from apps.accounts.models import User
    from apps.accounts.models_phone import PhoneVerificationChallenge
    from apps.accounts.services_phone_login import start_login
    from apps.integrations.models_sms import PlatformSmsSettings
    from tests.accounts.restore_helpers_m1d import PASSWORD, archive
    from tests.accounts.test_support_m1d import account
    from tests.accounts.test_phone_auth_p8 import code_from
    _config(patch)
    row = PlatformSmsSettings.objects.update_or_create(pk=1, defaults={"is_enabled": True, "provider": "twilio", "account_sid": "AC_test", "from_number": "+15005550006"})[0]
    row.set_auth_token("token-test")
    row.save()
    sent = []
    patch.setattr("apps.accounts.services_phone.send_sms", lambda *, to, body: sent.append({"to": to, "body": body}) or True)
    end = case.bounds[1]
    for (at, accepted), number in zip(((end - EDGE, True), (end, False)), NUMBERS, strict=True):
        user = account()
        user.email, user.phone_e164 = "", number
        user.save()
        User.objects.filter(pk=user.pk).update(phone_verified_at=timezone.now())
        user.refresh_from_db()
        archive(user)
        start_login(number)
        challenge = PhoneVerificationChallenge.objects.get(user=user)
        stamp(challenge, expires_at=end)
        freeze(patch, at)
        data = {"phone": number, "code": code_from(sent), "delivery": "web", "client_platform": "web", "new_password": PASSWORD}
        if accepted:
            invoke(data)
            user.refresh_from_db()
            assert user.is_active, (case.name, at)
        else:
            with pytest.raises(ValidationError):
                invoke(data)
            user.refresh_from_db()
            assert not user.is_active, (case.name, at)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.account_restore_email", "confirm_email", confirm_email),
    _case("accounts.account_restore_phone", "confirm_phone", confirm_phone),
))
DATABASE_CASES = set(CASES)
