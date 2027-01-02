"""A community track and a staff track in one space count as one analytics tenant."""

from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.accounts.channel_activity import _web_space_id
from apps.accounts.device_activity import record_device_activity
from apps.accounts.models_activity import DeviceActivityDay
from tests.accounts import deletion_factories as make
from tests.accounts.account_factories import device_grant, grant_staff_role, make_membership


@pytest.mark.django_db
def test_web_call_keeps_its_makerspace_when_person_holds_both_tracks():
    user, space = make.identity(), make.space()
    make_membership(user, space)
    grant_staff_role(user, space, role_slug="inventory_manager")
    key = f"channel-activity-spaces:{user.pk}"
    cache.delete(key)
    try:
        assert _web_space_id(SimpleNamespace(), user) == space.pk
        assert cache.get(key) == [space.pk]
        cache.set(key, [space.pk, space.pk])
        assert _web_space_id(SimpleNamespace(), user) == space.pk
    finally:
        cache.delete(key)


@pytest.mark.django_db
def test_new_native_app_version_updates_a_cached_activity_day(django_capture_on_commit_callbacks):
    user, space = make.identity(), make.space()
    membership = make_membership(user, space)
    grant = device_grant(user)
    day = timezone.localdate(timezone=ZoneInfo(space.timezone))
    key = f"device-activity:{grant.pk}:{space.pk}:{day.isoformat()}"
    cache.delete(key)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            record_device_activity(grant, membership, "1.0.0")
        with django_capture_on_commit_callbacks(execute=True):
            record_device_activity(grant, membership, "1.1.0")
        assert DeviceActivityDay.objects.get(grant=grant, makerspace=space).app_version == "1.1.0"
    finally:
        cache.delete(key)
