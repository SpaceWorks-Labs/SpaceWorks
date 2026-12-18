"""Revocation sweep discovery must not act on an account restored before its lock."""

import pytest
from django.db.models import QuerySet
from django.utils import timezone

from apps.accounts.apple_revocation import sweep_revocations
from apps.accounts.models import User
from apps.accounts.models_account_purge import AppleRevocation
from apps.accounts.models_social import SocialIdentity
from tests.accounts import deletion_factories as make


@pytest.mark.django_db
def test_revocation_backfill_skips_restored_account_after_discovery(monkeypatch):
    user = make.identity()
    User.objects.filter(pk=user.pk).update(is_active=False, deletion_requested_at=timezone.now())
    SocialIdentity.objects.create(user=user, provider="apple", provider_sub="apple-test-subject")
    iterator = QuerySet.iterator

    def restored_after_discovery(rows, *args, **kwargs):
        for pk in iterator(rows, *args, **kwargs):
            if rows.model is User:
                User.objects.filter(pk=user.pk).update(is_active=True, deletion_requested_at=None,
                                                       account_restored_at=timezone.now())
            yield pk

    monkeypatch.setattr(QuerySet, "iterator", restored_after_discovery)

    sweep_revocations(user.pk)

    assert not AppleRevocation.objects.filter(user=user).exists()
