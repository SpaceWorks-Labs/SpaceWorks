"""B12 F8: anonymous auth rows and expired refresh tokens do not grow for ever."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.accounts.models_social import SocialLoginNonce
from apps.accounts.services_challenge_purge import purge_spent_challenges

pytestmark = pytest.mark.django_db


def test_old_nonces_and_expired_tokens_are_purged():
    old = timezone.now() - timedelta(days=31)
    nonce = SocialLoginNonce.objects.create(provider="google", surface="member", delivery="web",
                                            client_platform="web", nonce_digest="b12" * 21, expires_at=old)
    user = User.objects.create_user(username="b12-purge")
    RefreshToken.for_user(user)
    RefreshToken.for_user(user)
    expired = OutstandingToken.objects.filter(user=user).first()
    OutstandingToken.objects.filter(pk=expired.pk).update(expires_at=old)
    purge_spent_challenges()
    assert not SocialLoginNonce.objects.filter(pk=nonce.pk).exists()
    assert not OutstandingToken.objects.filter(pk=expired.pk).exists()
    assert OutstandingToken.objects.filter(user=user).count() == 1


def _attestation(registration, digest, when):
    from apps.accounts.models_devices import DeviceAttestationChallenge

    return DeviceAttestationChallenge.objects.create(
        registration=registration, platform="apple", app_id="test.purge", signing_identity="test",
        environment="development", challenge_digest=digest * 64, expires_at=when)


def test_an_old_attestation_challenge_goes_unless_something_points_at_it():
    """The links are PROTECT: deleting a referenced row would stop the whole table's purge."""
    from apps.accounts.models_account_restore import AccountRestoreIntent
    from apps.accounts.models_devices import DeviceAttestationChallenge, NativeAppRegistration
    from apps.accounts.models_phone import PhoneChallengePurpose, PhoneVerificationChallenge

    old, later = timezone.now() - timedelta(days=31), timezone.now() + timedelta(hours=1)
    registration = NativeAppRegistration.objects.create(
        app_id="test.purge", platform="apple", environment="development", verifier_config_key="test",
        status=NativeAppRegistration.Status.APPROVED)
    loose, by_phone, by_restore = (_attestation(registration, digit, old) for digit in "123")
    user = User.objects.create_user(username="b12-attest")
    PhoneVerificationChallenge.objects.create(
        user=user, purpose=PhoneChallengePurpose.LOGIN, phone_e164="+919800000002", code_digest="x",
        attestation_challenge=by_phone, expires_at=later, last_sent_at=timezone.now())
    AccountRestoreIntent.objects.create(
        user=user, token_digest="4" * 64, credential_fingerprint="5" * 64, provider="google",
        nonce_digest="6" * 64, origin="https://app.example.test", redirect_uri="https://app.example.test/r",
        attestation_challenge=by_restore, expires_at=later)

    purge_spent_challenges()

    left = set(DeviceAttestationChallenge.objects.values_list("pk", flat=True))
    assert loose.pk not in left and {by_phone.pk, by_restore.pk} <= left
