"""Round 42 shard 02: the claim mail of a bought place, a paused host's notices, the released-file claim and the retry
of a reconciled outbox run.

Each case calls the real function just before, at and just after its limit. Where the function only writes a deadline,
the code that reads the deadline answers at those three instants. The lengths are written here as numbers.
"""
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import UUID

from django.utils import timezone
from django.utils.module_loading import import_string

from tests.census.round11_r40a_00_census_D04 import STEPS, case_of, freeze, no_db, row, table

_HOOK_KEY = "beat::apps.operations.cloud_jobs.reconciliation.reconcile_outbox"


def claim_mail(invoke, case, patch):
    from apps.events import orders_attendees as module
    from apps.events import orders_money_back, services_write_boundary
    from apps.events.models import Event, EventOrderSeat
    from apps.integrations import delivery_content
    freeze(case, patch)
    revision = "a" * 64
    digest = module.token_digest(module.invite_token(4, revision))
    fresh = NS(pk=7, status=Event.Status.PUBLISHED, title="Open day")
    seat = row(4, makerspace_id=8, event_id=7, status=EventOrderSeat.Status.UNCLAIMED,
               order=NS(status=module.EventOrder.Status.PAID), claim_token_digest=digest, attendee_email="a@example.test")

    @contextmanager
    def admitted(target, *, actor, command, revalidate, context=None):
        revalidate(fresh)
        yield fresh

    patch.setattr(services_write_boundary, "read_boundary", admitted)
    patch.setattr(orders_money_back, "money_back", lambda *a, **k: False)
    patch.setattr(delivery_content, "render", lambda *a, **k: None)
    patch.setattr(module, "_invite_body", lambda *a: "body")
    for step, mailed in zip(STEPS, (False, False, True)):  # not for an event that is over, from its end instant
        fresh.ends_at = case.now + step
        seat.event = fresh
        table(patch, EventOrderSeat, seat)
        log = NS(source_id=4, makerspace_id=8, to_email="a@example.test",
                 source_metadata={"revision": revision, "digest": digest})
        assert invoke(log) is mailed, (case.name, step)


def paused(invoke, case, patch):
    from apps.events import notification_sources
    from apps.events import paused_host as module
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.tenant_rls import context
    freeze(case, patch)
    dropped = []
    patch.setattr(notification_sources, "_drop", lambda envelope: dropped.append(envelope.pk))
    patch.setattr(context, "tenant_context", lambda *a, **k: nullcontext())
    envelope = row(3, makerspace_id=8, source_kind=sorted(module.AHEAD_ONLY)[0], event="published",
                   routing_snapshot={module.HELD: True})
    for step, late in zip(STEPS, (True, True, False)):  # news of a date is false from the instant the date starts
        dropped.clear()
        patch.setattr(module, "_event", lambda item, at=case.now + step: NS(starts_at=at))
        patch.setattr(module, "_paused", lambda event: False)
        assert invoke(envelope) is late, (case.name, step)
        assert dropped == ([3] if late else []), (case.name, step)
    waiting = row(3, makerspace_id=8, routing_snapshot={}, available_at=None)
    table(patch, NotificationEnvelope, waiting)
    patch.setattr(module, "_paused", lambda event: True)
    assert invoke(waiting) is True
    assert waiting.available_at == case.now + timedelta(minutes=5), (case.name, waiting.available_at)


def released_file(invoke, case, patch):
    from apps.backup.models import DeploymentRecoveryState
    from apps.makerspaces import purge_object_receipts as module
    from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
    freeze(case, patch)
    written = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            written.append(params)

    class Own:
        autocommit = False
        cursor = Cursor

        def close(self):
            pass

    patch.setattr(module.router, "db_for_write", lambda model, **_more: "default")
    patch.setattr(module, "connections", {"default": NS(ops=NS(quote_name=str), get_connection_params=dict)})
    patch.setattr(module.psycopg2, "connect", lambda **params: Own())
    invoke("space/file")
    (space, _endpoint, _bucket, name, due, made), = written
    assert (space, name, made) == (module.NO_SPACE, "space/file", case.now), case.name
    # The hourly sweep: it leaves the claimed file alone for one hour, and takes it at that instant.
    table(patch, DeploymentRecoveryState, row(1, mode=DeploymentRecoveryState.Mode.NORMAL))
    patch.setattr(module.bounded, "active", lambda: False)
    patch.setattr(module, "_most_urgent", lambda due_rows, **kwargs: [(r.pk, "b", "k") for r in due_rows])
    patch.setattr(module, "_reconcile_batch", lambda batch, now, ends: ({pk for pk, _bucket, _key in batch}, False))
    table(patch, TenantPurgeObjectReceipt, row(9, next_reconcile_at=due, source_makerspace_id_snapshot=space))
    for step, count in zip(STEPS, (0, 1, 1)):
        assert module.reconcile_purge_objects(now=case.now + timedelta(hours=1) + step) == count, (case.name, step)


def outbox_hook(scenario, patch):
    """The reconcile hook of the outbox task: after it the scheduler claims the task from that instant, not before."""
    from django.conf import settings

    from apps.backup import cloud_continuity
    from apps.backup.managed import writers
    from apps.backup.managed.models import ManagedCaptureState
    from apps.operations import models
    from apps.operations.cloud_jobs import catalog, journal
    from apps.operations.cloud_jobs import reconciliation as module
    from apps.operations.cloud_quotas import operator
    hooks = {task.path: task.reconcile_hook for task in catalog.all_declarations() if task.reconcile_hook}
    assert set(hooks.values()) == {_HOOK_KEY.removeprefix("beat::")}, hooks
    hook = import_string(_HOOK_KEY.removeprefix("beat::"))
    token = UUID(int=1)
    state = row(1, status="uncertain", token=token, generation=1, next_due_at=None, failure_code="x", checkpoint={},
                key=module.KEY, last_attempt_at=None, heartbeat_at=None)
    patch.setattr(operator, "require_operator", lambda actor: actor)
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "managed", raising=False)
    patch.setattr(cloud_continuity, "current_operation", lambda: "op")
    patch.setattr(writers, "assert_capture_drained", lambda *a: None)
    patch.setattr(ManagedCaptureState, "objects", NS(get=lambda **k: NS(paused_by="p")))
    patch.setattr(module, "task_guard", lambda *a: nullcontext(NS(check=lambda: None)))
    patch.setattr(module, "_require_domain_reconciled", lambda: None)
    patch.setattr(module, "record", lambda *a, **k: None)
    patch.setattr(journal, "record", lambda *a, **k: None)
    found = NS(select_for_update=lambda: NS(get=lambda **k: state))
    patch.setattr(models.CloudTaskState, "objects", found)
    patch.setattr(journal, "model", lambda name: NS(objects=found))
    no_db(patch)
    task = NS(key=module.KEY)
    for step, claimed in zip(STEPS, (False, True, True)):
        state.status, state.token, state.next_due_at = "uncertain", token, None
        patch.setattr(timezone, "now", lambda: scenario.now)
        assert hook("operator", token, "a" * 64) == module.KEY
        patch.setattr(timezone, "now", lambda at=scenario.now + step: at)
        got, why = journal.claim(task, NS(check=lambda: None))
        assert (got is state, why) == (claimed, "" if claimed else "not_due"), (scenario.name, step, why)


def stop_shown(invoke, case, patch):
    """A screen points at a stop for 24 hours (decision 2422), its first and last instant included."""
    from apps.devices.models import AdapterCommand
    from apps.machines.models import Machine
    from apps.devices.models import PrinterJob
    freeze(case, patch)
    table(patch, Machine)  # no stored machine: no tag-out is open
    table(patch, PrinterJob)  # and no start was carried out since the stop

    def stop(pk, at, by):
        return row(pk, capability="control", command="pause", params={}, makerspace_id=8, binding=NS(machine_id=5),
                   created_at=at, created_by_id=by,
                   status="queued")

    day_ago, reader = case.now - timedelta(hours=24), NS(pk=2)
    for step, shown in zip(STEPS, (False, True, True)):
        table(patch, AdapterCommand, stop(1, day_ago + step, 9))
        note = invoke(reader, 8, machine_id=5)
        assert note["last_stop_id"] == "1"
        assert (note["last_stop_at"] is not None) is shown, (case.name, step, note)
        # The reader's own later stop does not hide a colleague's stop of the last 24 hours.
        table(patch, AdapterCommand, stop(1, day_ago + step, 9), stop(2, case.now, reader.pk))
        note = invoke(reader, 8, machine_id=5)
        assert note["last_stop_before_yours"] is shown, (case.name, step, note)
        assert note["last_stop_at"] == (day_ago + step if shown else case.now), (case.name, step, note)


CASES = dict((
    case_of("events.orders_attendees", "prepare_invite", claim_mail),
    case_of("devices.stop_marks", "stop_note", stop_shown),
    case_of("events.paused_host", "hold", paused),
    case_of("makerspaces.purge_object_receipts", "claim_apart", released_file),
))
CASES[_HOOK_KEY] = outbox_hook
