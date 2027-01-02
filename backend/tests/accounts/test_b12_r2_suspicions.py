"""Suspicions settled in round 2: JWKS refetches, unfinished uploads and the cleanup order."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.cache.backends.locmem import LocMemCache
from django.utils import timezone

from apps.accounts import profile_photo_sweep, social_jwt
from apps.accounts.saved_details import tasks
from apps.accounts.saved_details.models import SavedDetailsObjectCleanup


def test_unknown_key_ids_refetch_the_key_set_at_most_once_per_interval(monkeypatch):
    cache = LocMemCache("b12-jwks", {})
    cache.clear()
    monkeypatch.setattr(social_jwt, "cache", cache)
    calls = []

    def get(url, **options):
        calls.append(url)
        raw = SimpleNamespace(read=lambda limit: b'{"keys": []}')
        return SimpleNamespace(status_code=200, headers={}, raw=raw, close=lambda: None)

    monkeypatch.setattr(social_jwt.requests, "get", get)
    url = "https://idp.example.test/jwks"

    social_jwt._fetch_jwks("google", url, refresh=False)
    for _ in range(5):
        social_jwt._fetch_jwks("google", url, refresh=True)

    assert len(calls) == 2  # the first load, then one refetch


def test_only_old_unfinished_profile_uploads_are_swept(monkeypatch):
    now = timezone.now()
    old, new = now - timedelta(days=2), now - timedelta(minutes=5)
    stale = "staging/account/7/profile/aaa"
    found = [{"Key": stale, "LastModified": old},
             {"Key": "staging/account/7/profile/bbb", "LastModified": new},
             {"Key": "staging/account/7/resume/ccc", "LastModified": old}]
    pages = SimpleNamespace(paginate=lambda **kwargs: [{"Contents": found}])
    monkeypatch.setattr(profile_photo_sweep.storage, "_client",
                        lambda: SimpleNamespace(get_paginator=lambda name: pages))
    deleted = []
    monkeypatch.setattr(profile_photo_sweep.storage, "delete_object", lambda key: deleted.append(key) or True)

    assert profile_photo_sweep.sweep_staged_profile_uploads(now) == 1
    assert deleted == [stale]


@pytest.mark.django_db
def test_a_first_cleanup_goes_ahead_of_the_repeats(monkeypatch):
    now = timezone.now()
    SavedDetailsObjectCleanup.objects.create(object_keys=["a"], completed_at=now, next_attempt_at=now - timedelta(days=1))
    first = SavedDetailsObjectCleanup.objects.create(object_keys=["b"], next_attempt_at=now)
    ran = []
    monkeypatch.setattr(tasks, "run_object_cleanup", ran.append)

    tasks.process_saved_details()

    assert ran[0] == first.pk
