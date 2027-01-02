"""D04 proofs for whose turn it is in the nightly backups and when a missed night is told, over rows in memory.

* ``moved_spaces._goes_on``  a move goes on while its freeze is renewed: at the end of the lease it has stopped
* ``nightly_turns._tried_at``  a try counts for 20 elapsed hours, also over a clock change; at exactly 20 it is over
* ``services_lease.lease_is_live``  a lease is live until ``leased_until``, not at it
* ``space_backup_schedule._tell_of_missed_nights``  late from 12 elapsed hours after the tick that first saw it due
* ``space_backup_schedule.run_due_space_backups``  takes as many spaces as ticks pass in the wait, each stamped now
* ``operation_failure_hooks.spaces_not_backed_up``  the scanner saw ``is_open``: an open alert, not opening hours
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.round11_r40a_00_census_D04 import STEPS, Rows, case_of, freeze, matches, no_db, nothing, row, table

HOUR = timedelta(hours=1)


def freeze_renewed(invoke, case, patch):
    from apps.backup.moved_spaces import Gate
    freeze(case, patch)
    for step, goes_on in zip(STEPS, (False, False, True)):
        frozen = row(1, state=Gate.State.QUIESCED, lease_expires_at=case.now + step)
        gone = row(2, state=Gate.State.MIGRATED_OUT, lease_expires_at=case.now + step)
        assert (matches(frozen, invoke()), matches(gone, invoke())) == (goes_on, True), (case.name, step)
    assert not matches(row(3, state=Gate.State.QUIESCED, lease_expires_at=None), invoke()), case.name


def tried_tonight(invoke, case, patch):
    for step, counts in zip(STEPS, (False, False, True)):
        at = case.now - 20 * HOUR + step
        for written in (at, at.astimezone(ZoneInfo("America/New_York"))):
            found = invoke({"attempts": 1, "attempted_at": written.isoformat()}, case.now)
            assert found == (at if counts else None), (case.name, step)
    assert invoke(None, case.now) is invoke({}, case.now) is None, case.name


def lease(invoke, case, patch):
    from apps.backup.services_lease import BackupLease
    freeze(case, patch)
    for step, live in zip(STEPS, (False, False, True)):
        other = row(2, name="another-lease", leased_until=case.now + HOUR)
        table(patch, BackupLease, row(1, name="deployment-backup", leased_until=case.now + step), other)
        assert invoke() is live, (case.name, step)
    table(patch, BackupLease, row(1, name="deployment-backup", leased_until=None))
    assert invoke() is False, case.name


def missed_nights(invoke, case, patch):
    from apps.backup import space_backup_schedule as module
    from apps.integrations import operation_failure_hooks
    freeze(case, patch)
    told, kept = [], {}
    patch.setattr(operation_failure_hooks, "spaces_not_backed_up", told.append)
    patch.setattr(module, "cache", NS(get=kept.get, set=lambda name, value, _ttl: kept.update({name: value})))
    patch.setattr(module, "moving_ids", lambda: {3})
    patch.setattr(module, "servable_queryset", lambda: Rows(row(1), row(3)))  # 3 is being moved: no missed night

    def tick(first_seen=None, completed=None, enabled=True):
        told.clear(), kept.clear()
        if first_seen:
            kept[module.DUE_SINCE] = {1: first_seen, 8: case.now - 99 * HOUR}  # 8 is no longer due
        turns = [row(5, scope="makerspace", trigger="nightly", makerspace=1, makerspace_id=1, completed_at=completed)]
        table(patch, module.BackupArchive, *(turns if completed else ()))
        invoke(enabled)
        return list(told), kept[module.DUE_SINCE]

    for step, late in zip(STEPS, (True, True, False)):
        first = case.now - 12 * HOUR + step
        assert tick(first) == ([True] if late else [], {1: first}), (case.name, step)
        assert tick(first, enabled=False) == ([False], {}), (case.name, step)  # switched off closes the alert
    for step, had_a_turn in zip(STEPS, (False, True, True)):
        wanted = ([False], {}) if had_a_turn else ([], {1: case.now})
        assert tick(completed=case.now - 20 * HOUR + step) == wanted, (case.name, step)


def tick_takes(invoke, case, patch):
    from apps.backup import services_archives, space_backup_schedule as module
    from apps.backup.operation_lock import OperationLockUnavailable
    no_db(patch)
    freeze(case, patch)
    spaces, taken, back, told = [row(pk) for pk in range(1, 21)], [], [], []
    wait = {}

    def started(space):
        if space.pk == 1:
            raise ValueError("cannot be started")
        return NS(pk=space.pk * 10)

    def busy(archives):
        raise OperationLockUnavailable("busy")

    for name, stand_in in (("end_spent", nothing), ("_tell_of_missed_nights", told.append), ("_nightly_archive", started),
                           ("take_up", lambda archive, at: taken.append((archive.pk, at))), ("give_back", back.append),
                           ("due_spaces", lambda limit: spaces[:limit]), ("_pause_seconds", lambda: wait["seconds"])):
        patch.setattr(module, name, stand_in)
    patch.setattr(module.space_pause, "needed", lambda: wait["seconds"] > 0)
    patch.setattr(module.settings, "SPACEWORKS_DEPLOYMENT_MODE", "selfhost")
    patch.setattr(services_archives, "archives_together", lambda archives: nullcontext())
    table(patch, module.PlatformBackupSettings, row(1, automatic_backups_enabled=True))
    for seconds, count in ((0, 2), (599, 2), (600, 4), (1199, 4), (1200, 6)):  # a tick is 600 seconds
        wait["seconds"] = seconds
        wanted = [pk * 10 for pk in range(2, 2 + count)]  # space 1 gives its place to the next
        for run, done, returned in ((len, count, []), (busy, 0, wanted)):
            taken.clear(), back.clear()
            patch.setattr(module, "_run_nightlies", run)
            assert invoke() == done, (case.name, seconds)
            assert (taken, back) == ([(pk, case.now) for pk in wanted], returned), (case.name, seconds)
    taken.clear(), told.clear()
    table(patch, module.PlatformBackupSettings, row(1, automatic_backups_enabled=False))
    assert (invoke(), taken, told) == (0, [], [False]), case.name


def missed_alert(invoke, case, patch):
    from apps.integrations import operation_failure_hooks as module
    told = []
    patch.setattr(module, "safely", lambda **facts: told.append(facts["recovered"]))
    for is_open, missed, wanted in ((False, True, [False]), (True, True, []), (True, False, [True]), (False, False, [])):
        told.clear()
        patch.setattr(module, "is_open", lambda *_which, answer=is_open: answer)
        invoke(missed)
        assert told == wanted, (case.name, is_open, missed)


CASES = dict((
    case_of("backup.moved_spaces", "_goes_on", freeze_renewed),
    case_of("backup.nightly_turns", "_tried_at", tried_tonight),
    case_of("backup.services_lease", "lease_is_live", lease),
    case_of("backup.space_backup_schedule", "_tell_of_missed_nights", missed_nights),
    case_of("backup.space_backup_schedule", "run_due_space_backups", tick_takes),
    case_of("integrations.operation_failure_hooks", "spaces_not_backed_up", missed_alert),
))
