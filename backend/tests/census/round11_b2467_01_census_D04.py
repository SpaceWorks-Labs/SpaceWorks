"""D04 proofs for the end of the last complete backup (decision 2467).

* ``retention.last_complete_until``  90 days of 24 hours after the expiry, or 14 after the notice if that is later
* ``retention.extra_days_over``  one that lacks files may take over at exactly the later of the two
* ``offsite_retention._limit_copies_of_deleted_spaces``  a copy of a deleted space ends 90 days after the purge, never later
* ``last_complete_notice``  one mail from 15 days before the end (the check runs daily); the day in it is the server's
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
LEAD = NOTICE + DAY
LOST = {"storage": {"not_captured": [{"bucket_kind": "private", "key": "k", "reason": "not in the store"}]}}


def until(invoke, case, patch):
    from apps.backup import retention
    told = {}
    patch.setattr(retention, "_noticed_at", lambda _model, pks: {str(pk): told["at"] for pk in pks if told})
    for edge in case.bounds:
        row = NS(pk=1, expires_at=edge - KEPT)
        for at, wanted in ((edge - NOTICE - EDGE, edge), (edge - NOTICE, edge), (edge - NOTICE + EDGE, edge + EDGE)):
            told.clear()
            freeze(patch, at)
            assert invoke(row) == invoke(row, at) == wanted, (case.name, at)
            told["at"] = at
            assert invoke(row, edge + KEPT) == wanted, (case.name, at)


def noticed(row, when):
    from apps.audit.models import AuditLog
    AuditLog.objects.create(action="backup.operator_notice_sent", target_type=row._meta.label_lower, target_id=str(row.pk),
                            meta={"notice": "last_complete_ending", "recipients": 1}, created_at=when)


def both_over(invoke, case, patch):
    """Over at the later one of 90 days after the expiry and 14 days after the notice, and never without a notice."""
    from apps.backup.models import BackupArchive
    end = case.bounds[1]
    for expires, told in ((end - KEPT, end - LEAD), (end - 2 * KEPT, end - NOTICE), (end - KEPT, end - NOTICE)):
        last, _later = archives(expires)
        rows = BackupArchive.objects.filter(pk=last.pk)
        assert invoke(rows, end + KEPT) == [], case.name
        noticed(last, told)
        for at, over in ((end - EDGE, False), (end, True), (end + EDGE, True)):
            assert invoke(rows, at) == ([last.pk] if over else []), (case.name, at)
            freeze(patch, at)
            assert bool(invoke(rows)) is over, (case.name, at)


def archives(expires):
    """The last complete backup of the server, and a later one that lacks a file."""
    from apps.backup.models import BackupArchive
    BackupArchive.objects.all().delete()
    shared = {"scope": "deployment", "makerspace": None, "trigger": "nightly", "status": "available"}
    last = fill(BackupArchive, **shared, completed_at=expires - DAY, expires_at=expires, manifest={})
    later = fill(BackupArchive, **shared, completed_at=expires, expires_at=expires + 10 * KEPT, manifest=LOST)
    return last, later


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
    return ((end - LEAD - EDGE, False), (end - LEAD, True), (end - EDGE, True), (end + KEPT, True))


def ending(invoke, case, patch):
    from apps.backup.models import BackupArchive
    end = case.bounds[1]
    last, _later = archives(end - KEPT)
    for at, due in _around_notice(end):
        assert list(invoke(BackupArchive.objects.filter(pk=last.pk), at)) == ([last] if due else []), (case.name, at)
    noticed(last, end - LEAD)
    for at, due in ((end - EDGE, True), (end, False)):  # over: the clean-up has it, no further mail
        assert list(invoke(BackupArchive.objects.filter(pk=last.pk), at)) == ([last] if due else []), (case.name, at)


def announce(invoke, case, patch):
    from apps.backup import last_complete_notice as module
    told = []
    patch.setattr(module, "_announce", lambda row, now, missing, **facts: told.append((row.pk, missing)) or 1)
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
    patch.setattr(module, "last_complete_until", lambda row, _now: row.expires_at + KEPT)
    start, end = case.bounds
    for at, day in ((start, case.date), (end - EDGE, case.date), (end, case.date + DAY)):
        texts.clear()
        assert invoke(NS(expires_at=at - KEPT), at, 1, space=None, link="/", destination="") == 0
        assert texts[0].count(day.isoformat()) == 2, (case.name, at)


_R, _O, _N = "backup.retention", "backup.offsite_retention", "backup.last_complete_notice"
_TABLE = ((_R, "last_complete_until", until), (_O, "_limit_copies_of_deleted_spaces", deleted_space), (_N, "_ending", ending), (_N, "notify_ending", announce),
          (_N, "_mail", local_day), (_R, "extra_days_over", both_over))
CASES = {key(module, name): callable_case(key(module, name), witness) for module, name, witness in _TABLE}
DATABASE_CASES = set(CASES) - {key(_R, "last_complete_until"), key(_N, "_mail")}
