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
