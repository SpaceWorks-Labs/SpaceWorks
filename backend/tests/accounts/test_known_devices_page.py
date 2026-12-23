"""line-web-01-r2 F6 (P6-F13, decision 2084): the remembered-device list is the standard page envelope.

`results` pages 24 at a time with `count`/`next`; `devices` stays the newest 100 for clients that predate paging.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import KnownDevice
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db


def _devices(user, n, salt):
    now = timezone.now()
    for i in range(n):
        KnownDevice.objects.create(user=user, device_hmac=f"{salt}{i:063d}", ua_label=f"Browser {i}",
                                   last_verified_at=now - timedelta(minutes=i))


def test_thirty_devices_page_twenty_four_then_six_and_count_only_your_own():
    me = make_user("kd-page-me", password="x-Strong-pass-12")
    _devices(me, 30, "a")
    _devices(make_user("kd-page-other", password="x-Strong-pass-12"), 3, "b")
    client = authenticated_client(me)

    first = client.get("/api/v1/auth/devices").json()
    assert first["count"] == 30
    assert first["next"] and "page=2" in first["next"]
    assert first["previous"] is None
    assert [row["label"] for row in first["results"]] == [f"Browser {i}" for i in range(24)]
    assert len(first["devices"]) == 30 and "remembered_days" in first

    second = client.get("/api/v1/auth/devices?page=2").json()
    assert second["count"] == 30 and second["next"] is None and second["previous"]
    assert [row["label"] for row in second["results"]] == [f"Browser {i}" for i in range(24, 30)]
    assert client.get("/api/v1/auth/devices?page=3").status_code == 404
