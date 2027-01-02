"""Persisted sweep world (wave 630, round 3): one shared fixture for scheduled-task cutoffs.

For each declared member the world seeds rows exactly one tick before, at, and one tick after the
cutoff of every channel, runs the real task body with a frozen clock, and compares the rows that
survived with the effect oracle. The cutoff is ``clock - retention`` in ABSOLUTE seconds (a cutoff
is an elapsed duration, so it is DST-invariant); only the clock moves across the five New York
scenarios. Expectations are the documented contract (strict "past" vs inclusive "due"), declared in
the table, never read back from the function. Settings the cutoff depends on are pinned per run.
"""
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_world import seed_world
from tests.census.inventory_census_D04 import BACKEND
from tests.census.scenarios_census_D04 import EDGE


@dataclass(frozen=True)
class Channel:
    """One cutoff of a sweep: rows older than ``retention`` take the effect."""
    name: str
    retention: timedelta
    inclusive: bool   # True: a row exactly at the cutoff takes the effect
    seed: object      # (world, extra, instant) -> model instance whose cutoff field == instant
    survives: object  # (instance) -> bool: the row still exists (effect NOT applied)


@dataclass(frozen=True)
class Sweep:
    operation: str
    channels: tuple
    prepare: object   # (world, patch) -> extra dict shared with seeds
    run: object       # (scenario.now, patch) -> sweep result
    check: object = None  # optional (result, applied: dict channel -> int) extra oracle


def sweep_case(sweep):
    def run(scenario, patch):
        present, absent = SOURCE_OPERATORS[sweep.operation]
        text = (BACKEND / sweep.operation.split("::")[0]).read_text(encoding="utf-8-sig")
        assert present in text and absent not in text, sweep.operation
        world = seed_world(scenario.now)
        extra = sweep.prepare(world, patch)
        plan = []  # (channel, [(row, expect_applied)])
        for channel in sweep.channels:
            cutoff = scenario.now - channel.retention
            rows = [(channel.seed(world, extra, cutoff + delta), applied) for delta, applied in (
                (-EDGE, True), (timedelta(), channel.inclusive), (EDGE, False))]
            plan.append((channel, rows))
        result = sweep.run(scenario.now, patch)
        counts = {}
        for channel, rows in plan:
            for row, applied in rows:
                row = type(row).objects.filter(pk=row.pk).first()
                assert (row is None or not channel.survives(row)) is applied, (
                    sweep.operation, channel.name, scenario.name, applied)
            counts[channel.name] = sum(applied for _, applied in rows)
        if sweep.check:
            sweep.check(result, counts)
    return run


def _station(world, patch):
    from apps.makerspaces.models import Station

    return {"station": Station.objects.create(makerspace=world.space, kind="scanner", name="census-" + uuid4().hex[:8])}


def _lease(world, extra, instant):
    from apps.makerspaces.models_station_leases import StationOperatorLease

    return StationOperatorLease.objects.create(
        makerspace=world.space, station=extra["station"], actor=world.actor, station_session_id=uuid4(),
        station_version=1, allowed_actions=["view_inventory"], issued_at=instant - timedelta(hours=1),
        expires_at=instant)


def _revocation(world, extra, instant):
    from apps.makerspaces.models_station_leases import StationSessionRevocation

    return StationSessionRevocation.objects.create(session_id=uuid4(), station=extra["station"], expires_at=instant)


def _lease_prepare(world, patch):
    from django.conf import settings

    patch.setattr(settings, "KIOSK_OPERATOR_LEASE_RETENTION_SECONDS", 7 * 24 * 60 * 60)
    return _station(world, patch)


def _lease_run(now, patch):
    from apps.makerspaces.station_lease_cleanup import purge_expired_operator_leases

    return purge_expired_operator_leases(now=now)


def _lease_check(result, applied):
    assert result["leases"] == applied["lease"] and result["revocations"] == applied["revocation"], result
    assert result["skipped"] == 0 and result["failed"] == 0, result


def _export(world, extra, instant):
    from apps.data_export.models import DataExportJob

    return DataExportJob.objects.create(
        makerspace=world.space, requested_by=world.actor, fidelity="REDACTED", status="available",
        object_key=f"data-exports/{world.space.pk}/census-{uuid4().hex}.zip", expires_at=instant)


def _export_run(now, patch):
    from django.utils import timezone

    from apps.data_export import storage
    from apps.data_export.models import DataExportJob
    from apps.data_export.tasks import purge_expired_exports_task

    deleted = []

    def delete_object(key):
        deleted.append(key)
        return True

    patch.setattr(storage, "delete_object", delete_object)
    expected = sorted(DataExportJob.objects.filter(expires_at__lte=now).values_list("object_key", flat=True))
    patch.setattr(timezone, "now", lambda: now)
    result = purge_expired_exports_task.run()
    assert sorted(deleted) == expected
    return result


def _export_check(result, applied):
    assert result == {"deleted": applied["export"], "skipped": 0}, result


SWEEPS = (
    # Leases are kept ``expires_at + 7 d`` and deleted strictly after it; a revocation is
    # deleted strictly after its own ``expires_at`` (module docstring: "past").
    Sweep("apps/makerspaces/station_lease_cleanup.py::purge_expired_operator_leases", (
        Channel("lease", timedelta(days=7), False, _lease, lambda row: True),
        Channel("revocation", timedelta(), False, _revocation, lambda row: True),
    ), _lease_prepare, _lease_run, _lease_check),
    # An export is purged once it has expired: ``expires_at <= now`` (inclusive, "due").
    Sweep("apps/data_export/tasks.py::purge_expired_exports_task", (
        Channel("export", timedelta(), True, _export, lambda row: True),
    ), lambda world, patch: {}, _export_run, _export_check),
)

# Source drift guard: (must contain, must not contain) for the query operators the documented
# inclusivity relies on; a flipped operator fails the proof instead of being re-blessed.
SOURCE_OPERATORS = {
    "apps/makerspaces/station_lease_cleanup.py::purge_expired_operator_leases": ("expires_at__lt=", "expires_at__lte"),
    "apps/data_export/tasks.py::purge_expired_exports_task": ("expires_at__lte=", "expires_at__lt="),
}


def sweep_cases():
    return {sweep.operation: sweep_case(sweep) for sweep in SWEEPS}
