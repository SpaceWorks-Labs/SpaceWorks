"""Lot D, shard 01: backup, restore and grouping limits, no database."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from django.db.models import Q

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.r40de_rows_census_D04 import ATOMIC, Rows, no_transactions
from tests.census.scenarios_census_D04 import EDGE, key

SECOND = timedelta(seconds=1)


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def _drain(seen):
    def pick(_result):
        got = list(seen)
        seen.clear()
        return got
    return pick


def socket_deadline(case, patch):
    """The request is refused from the deadline instant; before it the socket waits for exactly the rest."""
    from apps.backup import host_capability_socket as module
    end = case.bounds[1].timestamp()
    waited = []
    for now, late in ((end - 0.001, False), (end, True), (end + 0.001, True)):
        patch.setattr(module, "time", NS(monotonic=lambda now=now: now))
        connection = NS(recv=lambda size: b'{"a":1}\n', settimeout=waited.append)

        def pick(result):
            return result, [round(seconds, 4) for seconds in _drain(waited)(result)]

        if late:
            yield (connection,), {"deadline": end}, module.socket.timeout, None
        else:
            yield (connection,), {"deadline": end}, ({"a": 1}, [0.001]), pick
    yield (NS(recv=lambda size: b"{}\n", settimeout=waited.append),), {"deadline": None}, ({}, []), \
        lambda result: (result, _drain(waited)(result))


def writer_records(case, patch):
    """Finished writers are kept a day; an upload lease is dropped once it has passed."""
    from apps.backup.managed import writers, models_staging
    no_transactions(patch)
    now = case.bounds[1]
    freeze(patch, now)
    patch.setattr(writers, "_state", lambda: NS(paused_by=None))
    patch.setattr(writers, "transaction", ATOMIC)
    day = timedelta(days=1)
    finished = [NS(pk=i, finished_at=at, uncertain=False) for i, at in
                enumerate((now - day - EDGE, now - day, now - day + EDGE), 1)]
    leases = [NS(pk=i, expires_at=at) for i, at in enumerate((now - EDGE, now, now + EDGE), 1)]
    patch.setattr(writers.ManagedWriterBoundary, "objects", Rows(finished))
    patch.setattr(models_staging.ManagedPresignLease, "objects", Rows(leases))

    def pick(result):
        return result, [r.pk for r in finished if getattr(r, "deleted", False)], \
            [r.pk for r in leases if getattr(r, "deleted", False)]

    yield (), {"limit": 10}, ((1, 1), [1], [1]), pick


def offsite_prune(case, patch):
    """A copy is removed from its expiry instant, when a newer verified one exists."""
    from apps.backup import offsite_retention as module
    no_transactions(patch)
    model = module.BackupDestinationUpload
    now = case.bounds[1]
    gone = []
    patch.setattr(module.offsite_client, "destination_client", lambda destination: "s3")
    patch.setattr(module.offsite_client, "delete_remote", lambda *a: None)
    patch.setattr(module, "_mark_deleted", lambda pk: gone.append(pk) or True)

    def upload(pk, expires, attempt, completed, space=123, missing=0):
        return NS(pk=pk, files_missing_snapshot=missing, destination_id=1, scope_snapshot="s", makerspace_id_snapshot=space,
                  archive_completed_at_snapshot=completed, expires_at=expires, next_attempt_at=attempt,
                  state=model.State.BYTES_VERIFIED, destination=NS(pk=1, bucket="b", retired_at=None),
                  remote_locator="x")

    for expires, attempt, newer_space, wanted in (
            (now - EDGE, now, 123, True), (now, now, 123, True), (now + EDGE, now, 123, False),
            (now, now + EDGE, 123, False), (now, now, 999, False)):
        candidate = upload(1, expires, attempt, now - DAY)
        newer = upload(2, now + DAY, now, now - SECOND, newer_space)
        patch.setattr(model, "objects", Rows([candidate, newer]))
        yield (candidate, now), {}, wanted, None
    # A copy with files missing never replaces a complete one; it does replace another such copy (2459).
    for old, new, wanted in ((0, 1, False), (1, 1, True), (1, 0, True)):
        candidate = upload(1, now, now, now - DAY, missing=old)
        patch.setattr(model, "objects", Rows([candidate, upload(2, now + DAY, now, now - SECOND, missing=new)]))
        yield (candidate, now), {}, wanted, None
    # Once its extra days and the warning are over, a complete one gives way to one that lacks files (2467).
    from apps.backup import retention
    patch.setattr(retention, "_noticed_at", lambda _model, pks: {str(pk): now - 14 * DAY for pk in pks})
    patch.setattr(Rows, "model", model, raising=False)
    for expires, wanted in ((now - 90 * DAY + EDGE, False), (now - 90 * DAY, True), (now - 90 * DAY - EDGE, True)):
        candidate = upload(1, expires, now, now - DAY)
        patch.setattr(model, "objects", Rows([candidate, upload(2, now + DAY, now, now - SECOND, missing=1)]))
        yield (candidate, now), {}, wanted, None


def whole_minutes(case, patch):
    from apps.backup.pause_answer import minutes_left
    end = case.bounds[1]
    freeze(patch, end)
    minute = timedelta(minutes=1)
    for until, wanted in ((end - EDGE, 1), (end, 1), (end + EDGE, 2), (end + minute - EDGE, 2),
                          (end + minute, 2), (end + minute + EDGE, 3)):
        yield (until,), {}, wanted, None


def quiet_server(case, patch):
    """The wait counts from the recovery row's last change plus the upload drain."""
    from django.conf import settings
    from apps.backup import pause_answer
    from apps.backup.models import DeploymentRecoveryState
    end = case.bounds[1]
    patch.setattr(settings, "BACKUP_PRESIGN_DRAIN_SECONDS", 120, raising=False)
    drain = timedelta(seconds=120)
    for updated, wanted in ((end - drain - EDGE, 60), (end - drain, 60), (end - drain + EDGE, 120)):
        freeze(patch, end)
        patch.setattr(DeploymentRecoveryState, "objects", Rows([
            NS(pk=1, active_restore_id=None, updated_at=updated)]))
        patch.setattr(Rows, "values", lambda self, *names: Rows(vars(row) for row in self.rows), raising=False)
        yield (), {}, wanted, lambda got: got[1]


def usable_archive(case, patch):
    """A superseded archive is usable only before its expiry instant."""
    from apps.backup import retention
    from apps.backup.models import BackupArchive
    end = case.bounds[1]
    patch.setattr(retention, "superseded_archives", lambda rows, now: Rows([1]))
    patch.setattr(BackupArchive, "objects", Rows([]))
    archive = NS(pk=1, status=BackupArchive.Status.AVAILABLE, expires_at=end)
    for now, wanted in zip(_around(case), (True, False, False)):
        yield (archive,), {"now": now}, wanted, None
    freeze(patch, end - EDGE)
    yield (archive,), {}, True, None
    yield (NS(pk=1, status=BackupArchive.Status.AVAILABLE, expires_at=None),), {"now": end}, False, None


def waiting_rows(case, patch):
    """A waiting row is taken after the grace, and given up after a day."""
    from apps.backup import services_pending as module
    now = case.bounds[1]
    freeze(patch, now)
    failed, sent = [], []
    patch.setattr(module, "keep_going", lambda *a, **k: nullcontext())
    patch.setattr(module, "_fail_archive", lambda pk, *a, **k: failed.append(pk))
    patch.setattr(module, "_send_again", lambda ids: sent.extend(ids) or True)
    patch.setattr(module.PlatformBackupSettings, "objects", Rows([]))

    def row(pk, created):
        return NS(pk=pk, status=module.BackupArchive.Status.PENDING, build_holder=None, created_at=created,
                  backup_run=None, trigger=module.BackupArchive.Trigger.ON_DEMAND)

    grace, limit = module.GRACE, module.LIMIT
    patch.setattr(module.BackupArchive, "objects", Rows([
        row(1, now - grace - EDGE), row(2, now - grace), row(3, now - grace + EDGE),
        row(4, now - limit - EDGE), row(5, now - limit), row(6, now - limit + EDGE)]))
    assert (grace, limit) == (timedelta(minutes=5), timedelta(hours=24))

    def pick(result):
        return result, _drain(failed)(result), _drain(sent)(result)

    yield (), {}, (True, [4], [5, 6, 1]), pick


def missed_night(case, patch):
    """A refused nightly lock is news only when no run started within the window."""
    from apps.backup import cloud_operations, services_runs as module
    now = case.bounds[1]
    freeze(patch, now)
    told = []

    def refuse():
        raise module.OperationLockUnavailable("busy")

    patch.setattr(cloud_operations, "require_host", lambda reason: None)
    patch.setattr(module, "_schedule_locked", refuse)
    patch.setattr(module, "_alert_not_started", told.append)
    window = module.MISSED_AFTER
    for last, alerted in ((now - window - EDGE, True), (now - window, True), (now - window + EDGE, False)):
        told.clear()
        patch.setattr(module.PlatformBackupSettings, "objects", Rows([
            NS(pk=1, automatic_backups_enabled=True, last_scheduled_at=last)]))
        yield (), {}, module.OperationLockUnavailable, None
        assert told == (["backup_busy"] if alerted else []), (case.name, last, told)


def overview(case, patch):
    """A space is missed when its last nightly, and its creation, are older than the window; not while it moves."""
    from apps.backup import space_backup_schedule as module
    now = case.bounds[1]
    freeze(patch, now)
    limit = now - module.MISSED_AFTER

    def space(pk, last, created=limit - DAY):
        return NS(pk=pk, slug="s", name="n", created_at=created, last_nightly_at=last, last_backup_at=last)

    row = NS(automatic_backups_enabled=True, retention_days=3, last_success_at=None)
    patch.setattr(module.PlatformBackupSettings, "load", classmethod(lambda cls: row))
    patch.setattr(module, "backup_pause", lambda: {"one_space_pause": "space"})
    patch.setattr(module, "spaces_per_tick", lambda own: 1)
    patch.setattr(module, "upload_pause_minutes", lambda: 1)
    patch.setattr(module, "servable_queryset", lambda: Rows([
        space(1, limit - EDGE), space(2, limit), space(3, limit + EDGE), space(4, None),
        space(5, None, created=limit), space(6, None)]))  # 6 is moving
    patch.setattr(module, "moving_ids", lambda: {6})
    patch.setattr(module, "stopped_move_ids", lambda: set())
    patch.setattr(Rows, "order_by", lambda self, *names: self)
    yield (), {}, 2, lambda got: got["spaces_missed"]


def drain_wait(case, patch):
    from django.conf import settings
    from apps.backup import space_pause
    from apps.tenant_migration import source_gate_quiesce
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    end = case.bounds[1]
    freeze(patch, end)
    waited = []
    patch.setattr(settings, "BACKUP_PRESIGN_DRAIN_SECONDS", 0, raising=False)
    patch.setattr(space_pause, "_wait", waited.append)
    patch.setattr(source_gate_quiesce, "mark_quiesced", lambda lease, **_more: None)
    for until, wanted in ((end - EDGE, 0), (end, 0), (end + EDGE, EDGE.total_seconds()), (end + SECOND, 1.0)):
        patch.setattr(SourceMigrationGate, "objects", Rows([
            NS(makerspace_id=1, presign_drain_until=until), NS(makerspace_id=2, presign_drain_until=None),
            NS(makerspace_id=9, presign_drain_until=end + DAY)]))
        leases = [NS(makerspace_id=1), NS(makerspace_id=2)]
        yield (leases,), {}, [wanted], _drain(waited)


def taken_back_answers(case, patch):
    """Nothing is read from a clock: ``now`` here is the set of documents that are attached today."""
    from apps.backup import space_restore_answers as answers
    seen = []
    patch.setattr(answers.stored, "stored_rows", lambda label, space, q: {})
    patch.setattr(answers.stored, "_written", lambda archive, label: {
        1: {"state": answers.ATTACHED, "request": 5}})
    archive = NS(carries=lambda label: True, keep_live=lambda label, rows: seen.append(rows))
    found = NS(left_out={}, released={}, changes={})
    yield (NS(pk=123), archive, found, None), {}, None, None
    assert found.released == {} and seen == [[]], (case.name, found.released)


def leftover_retry(case, patch):
    """A failed deletion moves its restore to the back of the line with the instant of the failure."""
    from apps.backup import space_restore_leftovers as module
    no_transactions(patch)
    stamped = []

    class Waiting:
        def __init__(self, ops):
            self.ops = ops

        def exclude(self, **kwargs):
            return self

        def filter(self, *args, **kwargs):
            if "pk" in kwargs:
                return NS(update=lambda **values: stamped.append(values))
            return self

        def order_by(self, *args):
            return self

        def __getitem__(self, item):
            return self.ops

    op = NS(pk=1)
    stage = module.Op.Stage
    patch.setattr(module, "Op", NS(objects=Waiting([op]), Stage=stage))
    patch.setattr(module.DeploymentRecoveryState, "load", classmethod(lambda cls: NS(
        mode=module.DeploymentRecoveryState.Mode.NORMAL, active_restore_id=None)))
    patch.setattr(module, "transaction", ATOMIC)

    def boom(op, *_rest):
        raise RuntimeError("storage")

    patch.setattr(module, "delete_files_of_removed_rows", boom)
    patch.setattr(module, "Exists", lambda queryset: ("newer", True))  # a subquery stand-in
    for at in _around(case):
        freeze(patch, at)
        yield (), {}, [{"updated_at": at}], _drain(stamped)


def kept_files(case, patch):
    """Retention of every row is judged at one instant."""
    from apps.backup import space_restore_objects as module
    seen = []
    rule = NS(bucket=NS(value="b"), field_name="key")
    adapter = NS(query_fields=(), project=lambda row, now: seen.append(now) or NS(capture=True,
                                                                                retention_state="expired"))
    patch.setattr(module, "_rules_of", lambda label: [rule])
    patch.setattr(module, "adapter_for", lambda rule: adapter)
    rows = NS(values=lambda *names: NS(iterator=lambda chunk_size: iter([{"key": "k"}])))
    for at in _around(case):
        freeze(patch, at)
        result = {"b": {}}
        yield (rows, "label", result, set()), {}, ([at], {"b": {}}), \
            lambda _r, result=result: (_drain(seen)(_r), result)


def retried_copy(case, patch):
    """Only a restore applied later than this one blocks the retry, and the retry is stamped now."""
    from apps.backup import space_restore_runner as module
    applied = case.bounds[1]
    patch.setattr(module, "transaction", ATOMIC)
    patch.setattr(module, "lock_makerspace", lambda *a, **k: None)
    patch.setattr(module.audit, "record", lambda *a, **k: None)
    patch.setattr(module, "run_apply", lambda pk: "applied")
    stage = module.Op.Stage
    for other_at, space, blocked in ((applied - EDGE, "s", False), (applied, "s", False), (applied + EDGE, "s", True),
                                     (applied + DAY, "other", False)):
        for at in _around(case):
            freeze(patch, at)

            def op(pk, when, owner):
                return NS(pk=pk, applied_at=when, stage=stage.FAILED, error_code="objects_incomplete",
                          report=NS(objects_pending=True), makerspace=owner, makerspace_id=1, updated_at=None)

            mine = op(1, applied, "s")
            patch.setattr(module, "Op", NS(objects=Rows([mine, op(2, other_at, space)]), Stage=stage))
            if blocked:
                yield (1,), {}, module.SpaceRestoreError, None
            else:
                yield (1,), {}, ("applied", at), lambda result, mine=mine: (result, mine.updated_at)


def cancelled_ticket(case, patch):
    """The cancel time kept is the row's own, else the void's, else now."""
    from apps.backup import space_restore_stale as module
    label = "events.EventRegistration"
    live_at, void_at = case.bounds[0], case.bounds[1]
    patch.setattr(module, "_fields", lambda archive, name: {7: {"status": "registered", "version": 1}}
                  if name == label else {3: {"registration": 7}})
    member = NS(display_name="", username="u")
    for at in _around(case):
        freeze(patch, at + DAY)
        for cancelled, voided, wanted in ((live_at, void_at, live_at), (None, void_at, void_at),
                                          (None, None, at + DAY)):
            live = NS(pk=7, status="cancelled", status_before_cancel="registered", version=2,
                      cancelled_at=cancelled, member=member)
            seat = NS(pk=3, makerspace_id=123, status="void", voided_at=voided, registration=live,
                      event=NS(title="t"))
            model = NS(_base_manager=Rows([seat]), _meta=NS(verbose_name="ticket"))
            patch.setattr(module, "apps", NS(get_model=lambda name, model=model: model))
            found = NS(changes={label: {}}, tickets_cancelled=[])
            yield (NS(pk=123), "archive", found), {}, wanted.isoformat(), \
                lambda _r, found=found: found.changes[label][7]["cancelled_at"]


def sent_broadcast(case, patch):
    """A send made since the backup is closed with the instant of the restore."""
    from apps.backup import space_restore_stale as module
    label = "events.EventBroadcast"
    patch.setattr(module, "CAMPAIGNS", {label: ("event", "title")})
    patch.setattr(module, "_fields", lambda archive, name: {1: {"status": "queued", "version": 1,
                                                                "available_at": "x"}})
    live = NS(pk=1, makerspace_id=123, status="sent", version=2, event=NS(title="t"))
    patch.setattr(module, "apps", NS(get_model=lambda name: NS(_base_manager=Rows([live]))))
    for at in _around(case):
        freeze(patch, at)
        found = NS(changes={label: {}}, broadcasts_cancelled=[])
        yield (NS(pk=123), "archive", found), {}, {
            "status": "cancelled", "completed_at": at.isoformat(), "available_at": None}, \
            lambda _r, found=found: found.changes[label][1]


def sold_stock(case, patch):
    """No clock: ``then`` and ``now`` are the linked product's id at the backup and today."""
    from apps.backup import space_restore_stock as module
    from apps.shop import models
    movements = {("sale", "returned"): NS(values_list=lambda *a: NS(annotate=lambda *a: [(1, -2), (2, -3)])),
                 ("restock", "count", "damage", "internal_use"): NS(values_list=lambda *a, **k: [])}
    patch.setattr(module, "_movements", lambda space, archive, kinds: movements[kinds])
    same, moved = NS(pk=1, linked_product_id=10), NS(pk=2, linked_product_id=12)
    patch.setattr(models, "ShopVariant", NS(_base_manager=Rows([same, moved])))
    archive = NS(rows=lambda label: [{"pk": 1, "fields": {"linked_product": 10}},
                                     {"pk": 2, "fields": {"linked_product": 11}}])
    yield ("space", archive, {10, 11, 12}), {}, ([(same, 10, -2)], [(moved, [11, 12])]), None


def abandoned_gate(case, patch):
    """A gate is abandoned only once its lease is strictly behind the sweep's instant."""
    from apps.backup import tasks_space_restore as module
    from apps.backup.models import MakerspaceRestoreOperation as Op
    from apps.tenant_migration import source_gate
    from apps.tenant_migration.models import SourceMigrationGate
    now = case.bounds[1]
    opened = []
    patch.setattr(source_gate, "recover_expired", lambda space, actor, now: opened.append((space, now)))
    state = SourceMigrationGate.State.QUIESCED
    for lease, abandoned in ((now - EDGE, True), (now, False), (now + EDGE, False)):
        patch.setattr(SourceMigrationGate, "objects", Rows([
            NS(owner_id=1, state=state, lease_expires_at=lease)]))
        patch.setattr(Op, "objects", Rows([NS(pk=1, makerspace="s", confirmed_by="a"),
                                           NS(pk=2, makerspace="other", confirmed_by="a")]))
        opened.clear()
        yield (now,), {}, [("s", now)] if abandoned else [], _drain(opened)


def private_facts(scenario, patch):
    """A member's age is counted on the space's own calendar day."""
    from apps.groupings import smart
    seen = []
    patch.setattr(smart.MembershipUnit, "objects", Rows([]))
    patch.setattr(smart.MembershipGroupingValue, "objects", Rows([]))
    patch.setattr(smart, "_latest_term", lambda pk: None)
    patch.setattr(smart.facts_mod, "answer_and_age_facts",
                  lambda space, pairs, day: seen.append(day) or {4: ({}, day)})
    membership = NS(pk=4, user_id=5, makerspace=scenario.space(), status="active", created_at=scenario.bounds[0])
    end = scenario.bounds[1]
    for now, day in ((end - EDGE, scenario.date), (end, scenario.date + DAY), (end + EDGE, scenario.date + DAY)):
        facts = smart.facts_for(membership, now)
        assert facts.private_facts() == ({}, day), (scenario.name, now)
    assert seen == [scenario.date, scenario.date + DAY, scenario.date + DAY]


CASES = register((
    ("backup.host_capability_socket", "CapabilitySocketServer._read_document", socket_deadline),
    ("backup.managed.writers", "prune_writer_records", writer_records),
    ("backup.offsite_retention", "_prune_if_redundant", offsite_prune),
    ("backup.pause_answer", "minutes_left", whole_minutes),
    ("backup.pause_answer", "quiesced", quiet_server),
    ("backup.retention", "is_usable", usable_archive),
    ("backup.services_pending", "sweep_waiting_archives", waiting_rows),
    ("backup.services_runs", "schedule_deployment_backup", missed_night),
    ("backup.space_backup_schedule", "schedule_overview", overview),
    ("backup.space_pause", "_settle", drain_wait),
    ("backup.space_restore_answers", "_applications", taken_back_answers),
    ("backup.space_restore_leftovers", "delete_what_was_left", leftover_retry),
    ("backup.space_restore_objects", "_collect_kept_for_a_time", kept_files),
    ("backup.space_restore_runner", "retry_space_objects", retried_copy),
    ("backup.space_restore_stale", "_refunded_tickets", cancelled_ticket),
    ("backup.space_restore_stale", "_sent_broadcasts", sent_broadcast),
    ("backup.space_restore_stock", "_sold_since", sold_stock),
    ("backup.tasks_space_restore", "_reopen_abandoned_spaces", abandoned_gate),
))
CASES[key("groupings.smart", "facts_for.private_facts")] = private_facts
