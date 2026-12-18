"""FIX-906 (D03 round 9): ending an expired watch is conditional on it still being active and still expired."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.devices.models import AdapterBinding, AdapterWatch
from apps.devices.services_adapter_core import AdapterError
from apps.devices.services_adapter_media import _live
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = pytest.mark.django_db


def _watch(case, expires_at):
    binding = AdapterBinding.objects.get(pk=case["binding_id"])
    return AdapterWatch.objects.create(makerspace=case["space"], binding=binding, viewer=case["manager"],
                                       expires_at=expires_at)


def test_a_watch_extended_after_it_was_read_expired_is_not_ended():
    case = adapter_case("fix906-live", caps=("status", "media.stream"))
    stale = _watch(case, timezone.now() - timedelta(seconds=5))
    AdapterWatch.objects.filter(pk=stale.pk).update(expires_at=timezone.now() + timedelta(minutes=5))
    with pytest.raises(AdapterError):
        _live(stale)
    stale.refresh_from_db()
    assert stale.status == AdapterWatch.Status.ACTIVE and stale.ended_at is None


def test_a_watch_that_is_still_expired_is_ended():
    case = adapter_case("fix906-live-end", caps=("status", "media.stream"))
    watch = _watch(case, timezone.now() - timedelta(seconds=5))
    with pytest.raises(AdapterError):
        _live(watch)
    watch.refresh_from_db()
    assert watch.status == AdapterWatch.Status.ENDED and watch.ended_at is not None
