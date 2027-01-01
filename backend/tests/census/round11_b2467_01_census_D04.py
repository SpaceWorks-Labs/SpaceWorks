"""D04 proofs for the end of the last complete backup (decision 2467).

* ``retention.last_complete_until``  90 days of 24 hours after the expiry, whatever the clocks do
* ``retention.superseded_archives`` and ``replacements``  one that lacks files takes over at exactly that instant
* ``offsite_retention._limit_copies_of_deleted_spaces``  a copy of a deleted space ends 90 days after the purge, never later
* ``last_complete_notice``  one mail from 14 days before the end up to the end; the day in it is the server's
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY, KEPT, NOTICE = timedelta(days=1), timedelta(days=90), timedelta(days=14)
LOST = {"storage": {"not_captured": [{"bucket_kind": "private", "key": "k", "reason": "not in the store"}]}}


def until(invoke, case, patch):
    for edge in case.bounds:
        assert invoke(edge) == edge + KEPT, case.name


def archives(expires):
    """The last complete backup of the server, and a later one that lacks a file."""
    from apps.backup.models import BackupArchive
    BackupArchive.objects.all().delete()
    shared = {"scope": "deployment", "makerspace": None, "trigger": "nightly", "status": "available"}
    last = fill(BackupArchive, **shared, completed_at=expires - DAY, expires_at=expires, manifest={})
    later = fill(BackupArchive, **shared, completed_at=expires, expires_at=expires + 10 * KEPT, manifest=LOST)
    return last, later


def takes_over(invoke, case, patch):
    from apps.backup.models import BackupArchive
    end = case.bounds[1]
    last, _later = archives(end - KEPT)
    for at, over in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        assert list(invoke(BackupArchive.objects.all(), at)) == ([last] if over else []), (case.name, at)
        freeze(patch, at)
        assert invoke(BackupArchive.objects.all()).exists() is over, (case.name, at)


def replaces(invoke, case, patch):
    end = case.bounds[1]
    last, later = archives(end - KEPT)
    for at, over in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        assert list(invoke(last, at)) == ([later] if over else []), (case.name, at)
        freeze(patch, at)
        assert invoke(last).exists() is over, (case.name, at)


def deleted_space(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.backup.models import BackupDestination, BackupDestinationUpload as Upload
    purged = case.bounds[1]
    AuditLog.objects.create(action="makerspace.purged", meta={"makerspace_id": 987654}, created_at=purged)
    for expires in (purged + KEPT - EDGE, purged + KEPT, purged + KEPT + EDGE, purged + 40 * KEPT):
        row = fill(Upload, **{"destination": fill(BackupDestination), "scope_snapshot": "makerspace",
                            "makerspace_id_snapshot": 987654, "state": Upload.State.BYTES_VERIFIED,
                            "archive_completed_at_snapshot": purged - DAY, "next_attempt_at": purged,
                            "verified_at": purged, "verified_size_bytes": 1, "expires_at": expires})
        invoke(purged + DAY)
        row.refresh_from_db()
        assert row.expires_at == min(expires, purged + KEPT), (case.name, expires)


def _around_notice(end):
    return ((end - NOTICE - EDGE, False), (end - NOTICE, True), (end - EDGE, True), (end, False))


def ending(invoke, case, patch):
    from apps.backup.models import BackupArchive
    end = case.bounds[1]
    last, _later = archives(end - KEPT)
    for at, due in _around_notice(end):
        assert list(invoke(BackupArchive.objects.filter(pk=last.pk), at)) == ([last] if due else []), (case.name, at)


def announce(invoke, case, patch):
    from apps.backup import last_complete_notice as module
    told = []
    patch.setattr(module, "_tell", lambda row, missing, **facts: told.append((row.pk, missing)) or 1)
    end = case.bounds[1]
    last, _later = archives(end - KEPT)
    for at, due in _around_notice(end):
        told.clear()
        assert invoke(at) == int(due) and told == ([(last.pk, 1)] if due else []), (case.name, at)
        freeze(patch, at)
        assert invoke() == int(due), (case.name, at)


def local_day(invoke, case, patch):
    from apps.backup import last_complete_notice as module
    texts = []
    patch.setattr("apps.operations.operator_alerts.recipients", lambda: [NS(email="root@example.test")])
    patch.setattr(timezone, "get_default_timezone", lambda: ZoneInfo("America/New_York"))
    patch.setattr(module, "notify_superadmins", lambda subject, text, **_facts: texts.append(subject + text) or 0)
    patch.setattr(module, "date_format", lambda moment, _style: moment.date().isoformat())
    start, end = case.bounds
    for at, day in ((start, case.date), (end - EDGE, case.date), (end, case.date + DAY)):
        texts.clear()
        assert invoke(NS(expires_at=at - KEPT), 1, space=None, link="/") == 0
        assert texts[0].count(day.isoformat()) == 2, (case.name, at)


_R, _O, _N = "backup.retention", "backup.offsite_retention", "backup.last_complete_notice"
_TABLE = ((_R, "last_complete_until", until), (_R, "superseded_archives", takes_over), (_R, "replacements", replaces),
          (_O, "_limit_copies_of_deleted_spaces", deleted_space), (_N, "_ending", ending), (_N, "notify_ending", announce),
          (_N, "_tell", local_day))
CASES = {key(module, name): callable_case(key(module, name), witness) for module, name, witness in _TABLE}
DATABASE_CASES = set(CASES) - {key(_R, "last_complete_until"), key(_N, "_tell")}
