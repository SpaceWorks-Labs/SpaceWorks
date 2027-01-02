"""Round 16 shard 09 (decisions 760, 898): backup capture checks that compare a stored expiry with the capture instant (the arguments carry every row; no database needed).

* ``runs._coverage_row_errors``  an otherwise perfect coverage row reports ``archive_expired`` exactly when ``archive.expires_at <= now`` (the expiry instant itself is expired)
* ``serializers_admin.EventWriteSerializer.validate``  ``ends_at >= starts_at`` and ``registration_cutoff_at <= starts_at`` (both inclusive); a cutoff instant AND lead minutes together are refused
* ``services_core._validate``  an event may end AT its start (``ends_at < starts_at`` refuses)
* ``serializers_ticketing_public.EventTicketingPublicSerializer.get_ticket_types``  a ticket is on sale from ``sales_start_at`` (inclusive) until ``sales_end_at`` (exclusive)
* ``event_page_draft_verification.owner_window``  a series' window is its LOCAL start (in the series zone) as a UTC instant plus ``duration_minutes`` of elapsed time; an event's is its own stored instants
* ``object_reference_retention.event_asset_projection``  a READY event asset whose ``expires_at <= capture_at`` refuses capture (retention finalisation owes it first); one microsecond earlier it projects
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def coverage_errors(invoke, case, patch):
    from apps.backup.models import BackupArchive, BackupRunCoverage
    start, end = case.bounds
    run = NS(pk=uuid4())
    archive = NS(pk=uuid4(), status=BackupArchive.Status.AVAILABLE, scope=BackupArchive.Scope.MAKERSPACE, makerspace_id=7,
                 manifest={"covered_makerspace_ids": [7], "backup_run_id": str(run.pk)}, archive_sha256="ab" * 32,
                 completed_at=start, expires_at=end, backup_run_id=run.pk)
    coverage = NS(path=BackupRunCoverage.Path.TENANT, state=BackupRunCoverage.State.COVERED, archive_id_snapshot=archive.pk,
                  makerspace_id_snapshot=7, archive_sha256_snapshot=archive.archive_sha256, completed_at_snapshot=start)
    for now, errors in ((end - EDGE, []), (end, ["archive_expired"]), (end + EDGE, ["archive_expired"])):
        assert invoke(run, coverage, archive, False, now) == errors, (case.name, now)
    archive.expires_at = None
    assert invoke(run, coverage, archive, False, end) == ["archive_expired"], case.name


def event_asset(invoke, case, patch):
    from apps.backup.build_errors import BackupBuildError
    end = case.bounds[1]
    row = {"state": "ready", "expired_at": None, "expired_size_bytes": 0, "expires_at": end, "actual_bytes": 5, "sha256": "a" * 64}
    for capture_at, allowed in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        try:
            got = invoke(dict(row), capture_at).expected_size_bytes == 5
        except BackupBuildError:
            got = False
        assert got is allowed, (case.name, capture_at)
    assert invoke({**row, "expires_at": None}, end + timedelta(days=3650)).expected_sha256 == "a" * 64, case.name


def owner_window(invoke, case, patch):
    from datetime import datetime, time, timezone as dt_timezone
    from zoneinfo import ZoneInfo
    from apps.events.models import Event, EventSeries
    start, end = case.bounds
    zone = ZoneInfo("America/New_York")
    for clock in (time(0, 0), time(2, 30), time(23, 59)):
        series = EventSeries(dtstart_local_date=case.date, dtstart_local_time=clock, recurrence_timezone="America/New_York", duration_minutes=90)
        lo, hi = invoke(series)
        assert lo == datetime.combine(case.date, clock, tzinfo=zone).astimezone(dt_timezone.utc), (case.name, clock)
        assert hi - lo == timedelta(minutes=90), (case.name, clock)
    midnight, _ = invoke(EventSeries(dtstart_local_date=case.date, dtstart_local_time=time(0, 0), recurrence_timezone="America/New_York", duration_minutes=60))
    assert midnight == start, case.name  # the scenario day opens at New York's local midnight
    event = Event(starts_at=start, ends_at=end)
    assert invoke(event) == (start, end), case.name


def write_validate(invoke, case, patch):
    from rest_framework.serializers import ValidationError
    end = case.bounds[1]

    def refused(**attrs):
        try:
            invoke(NS(instance=None), attrs)
        except ValidationError:
            return True
        return False
    assert refused(starts_at=end, ends_at=end - EDGE), case.name
    assert not refused(starts_at=end, ends_at=end) and not refused(starts_at=end, ends_at=end + EDGE), case.name
    assert not refused(starts_at=end, ends_at=end + timedelta(hours=1), registration_cutoff_at=end), case.name
    assert refused(starts_at=end, ends_at=end + timedelta(hours=1), registration_cutoff_at=end + EDGE), case.name
    assert refused(starts_at=end, ends_at=end, registration_cutoff_at=end - EDGE, registration_cutoff_lead_minutes=5), case.name


def core_validate(invoke, case, patch):
    from rest_framework.serializers import ValidationError
    from apps.events.models import Event
    end = case.bounds[1]
    for starts, ends, ok in ((end, end - EDGE, False), (end, end, True), (end, end + EDGE, True)):
        event = Event(starts_at=starts, ends_at=ends)
        event.full_clean = lambda **kwargs: None
        try:
            invoke(event)
            got = True
        except ValidationError:
            got = False
        assert got is ok, (case.name, ends)


def ticket_types(invoke, case, patch):
    end = case.bounds[1]
    own = NS(context={}, _feature_flags=lambda obj: {"tickets": True, "membership": False})

    def sold(**window):
        row = NS(**{"pk": 1, "makerspace_id": 3, "purpose": "participant", "sales_start_at": None, "sales_end_at": None,
                    "audience": "public", "name": "Census ticket", "amount": 0, "is_hidden": False, "tier_group": "", **window})
        obj = NS(makerspace_id=3, show_registration_count=False, public_ticket_rows=[row])
        return [item["id"] for item in invoke(own, obj)]
    for at, (opened, open_until) in zip((end - EDGE, end, end + EDGE), ((False, True), (True, False), (True, False)), strict=True):
        freeze(patch, at)
        assert (sold(sales_start_at=end) == [1]) is opened, (case.name, "start", at)
        assert (sold(sales_end_at=end) == [1]) is open_until, (case.name, "end", at)


CASES = {
    key("backup.event_page_draft_verification", "owner_window"):
        callable_case(key("backup.event_page_draft_verification", "owner_window"), owner_window),
    key("events.serializers_admin", "EventWriteSerializer.validate"):
        callable_case(key("events.serializers_admin", "EventWriteSerializer.validate"), write_validate),
    key("events.services_core", "_validate"): callable_case(key("events.services_core", "_validate"), core_validate),
    key("events.serializers_ticketing_public", "EventTicketingPublicSerializer.get_ticket_types"):
        callable_case(key("events.serializers_ticketing_public", "EventTicketingPublicSerializer.get_ticket_types"), ticket_types),
    key("backup.runs", "_coverage_row_errors"): callable_case(key("backup.runs", "_coverage_row_errors"), coverage_errors),
    key("backup.object_reference_retention", "event_asset_projection"):
        callable_case(key("backup.object_reference_retention", "event_asset_projection"), event_asset),
}
