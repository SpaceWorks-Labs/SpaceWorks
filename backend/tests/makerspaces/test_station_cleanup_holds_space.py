"""The daily removal of old kiosk sign-ins is a write of the space: it holds the space, and a space that is being moved waits."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.makerspaces import station_lease_cleanup
from apps.makerspaces.models import Station
from apps.makerspaces.models_station_leases import StationOperatorLease, StationSessionRevocation
from tests.account_split.sweep_g1_helpers import event_staff
from tests.closed_space_helpers import close, move_out
from tests.makerspaces.test_kiosk_stations import kiosk_settings, kiosk_space  # noqa: F401

pytestmark = pytest.mark.django_db


def _old_rows(slug, now):
    space = kiosk_space(slug)
    station = Station.objects.create(makerspace=space, kind="handover", name="Front")
    StationOperatorLease.objects.create(
        makerspace=space, station=station, actor=event_staff(space, username=f"staff-{slug}"),
        station_session_id=uuid4(), station_version=1, issued_at=now - timedelta(days=30), expires_at=now - timedelta(days=29))
    StationSessionRevocation.objects.create(session_id=uuid4(), station=station, expires_at=now - timedelta(days=1))
    return space


def _left(space):
    return (StationOperatorLease.objects.filter(makerspace=space).count(),
            StationSessionRevocation.objects.filter(station__makerspace=space).count())


def test_both_removals_hold_the_space_first(monkeypatch):
    now, seen = timezone.now(), []
    space = _old_rows("station-hold", now)
    lock = station_lease_cleanup.lock_makerspace_rows

    def locking(ids, **options):
        seen.append((tuple(ids), options["role"], _left(space)))
        return lock(ids, **options)

    monkeypatch.setattr(station_lease_cleanup, "lock_makerspace_rows", locking)
    counts = station_lease_cleanup.purge_expired_operator_leases(now=now)
    assert seen == [((space.pk,), "write", (1, 1)), ((space.pk,), "write", (0, 1))]
    assert (counts["leases"], counts["revocations"], _left(space)) == (1, 1, (0, 0))


@pytest.mark.parametrize("how, left", [("archived", (0, 0)), ("suspended", (0, 0)), ("migrated_out", (1, 1))])
def test_an_archived_or_paused_space_is_cleaned_and_a_moved_one_waits(how, left):
    now = timezone.now()
    shut, other = _old_rows(f"station-{how}", now), _old_rows(f"station-open-{how}", now)
    move_out(shut) if how == "migrated_out" else close(shut, how)
    station_lease_cleanup.purge_expired_operator_leases(now=now)
    assert (_left(shut), _left(other)) == (left, (0, 0))
