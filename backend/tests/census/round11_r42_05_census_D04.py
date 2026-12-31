"""Round 42 shard 05: the tag-out clean-up (called-back jobs, the retry window, stop commands, offline access lists),
incident follow-up notices and the maintenance reminder subject.

Rows one microsecond before, at and after each limit are answered by the function's own query. Lengths are written
here as numbers, so a changed number fails as well as a changed comparison.
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import Rows, STEPS, case_of, freeze, no_db, nothing, row, table


class _Creating(Rows):
    def create(self, **fields):
        made = row(99, **fields)
        self.store.append(made)
        return made


def called_back_jobs(invoke, case, patch):
    from apps.devices import tagout_hold as module
    from apps.devices.services_commands import JOB_COMMAND_KINDS
    seen = []
    patch.setattr(module, "lock_job_parents", lambda device, jobs: seen.append(device))
    patch.setattr(module, "_job_stopped", lambda *a: True)
    machine = NS(pk=4, makerspace_id=1, makerspace=NS())
    commands, jobs = [], []
    for i, step in enumerate(STEPS, 1):
        command = row(i, status=module.JOB.CANCELLED, last_error_code=module.SUPERSEDED, attempts=1,
                      kind=sorted(JOB_COMMAND_KINDS)[0])
        commands.append(command)
        jobs.append(row(i, makerspace_id=1, machine_id=4, device=i, command=command, command_id=i, state="",
                        created_at=case.now - timedelta(days=7) + step))
    table(patch, module.PrinterJob, *jobs)
    table(patch, module.DeviceCommand, *commands)
    assert invoke(machine, None, case.now) == ([], 0) and seen == [2, 3], (case.name, seen)


def queued_stop(invoke, case, patch):
    from apps.devices import services_adapter_commands as commands, services_adapter_webhook as webhook
    from apps.devices import tagout_hold as module
    no_db(patch)
    patch.setattr(commands, "supersede_starts", nothing)
    patch.setattr(webhook, "wake", nothing)
    patch.setattr(module.audit, "record", nothing)
    machine = NS(makerspace=None)
    device = NS(status=module.Device.Status.ACTIVE, key_version=1, pk=2)
    binding = NS(pk=3, device=device, device_id=2, enabled=True)
    since = case.now - timedelta(minutes=1)
    for step, already in zip(STEPS, (False, True, True)):  # a stop made at or after `since` is not repeated
        earlier = row(1, binding=binding, capability="control", command="pause", created_at=since + step)
        rows = table(patch, module.AdapterCommand, earlier, kind=_Creating)
        assert invoke(machine, None, case.now, since, binding, "control", "pause", {}) is True
        made = rows.store[1:]
        assert len(made) == (0 if already else 1), (case.name, step)
        for new in made:  # the stop waits ten minutes for the adapter
            assert new.expires_at == case.now + timedelta(seconds=600), (case.name, new.expires_at)


def held_machine(invoke, case, patch):
    from apps.devices import services_adapter_commands as commands
    from apps.devices import tagout_hold as module
    freeze(case, patch)
    failed, queued = [], []
    start = row(1, makerspace_id=1, binding=NS(machine_id=4), capability="control", command="power",
                params={"on": True}, status=module.Status.QUEUED, device="d")
    table(patch, module.AdapterCommand, start)
    patch.setattr(commands, "_fail_delivery", lambda *a: failed.append(a[-1]))
    patch.setattr(module, "_owed_stops", lambda machine: [("b", "control", "pause", {}, False)])
    patch.setattr(module, "_hold_jobs", lambda machine, actor, now: (failed.append(now) or ([], 0)))
    patch.setattr(module, "_queue_stop", lambda *a: queued.append(a[2:4]) or True)
    since = case.now - timedelta(hours=1)
    assert invoke(NS(pk=4, makerspace_id=1), None, since=since)["stop_queued"] is True
    assert failed == [case.now, case.now] and queued == [(case.now, since)], (case.name, failed, queued)


def retried_holds(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.devices import tagout_hold as module
    no_db(patch)
    started = [case.now - timedelta(hours=24) + step for step in STEPS] + [case.now - timedelta(hours=1)]
    table(patch, module.MachineDowntime, *[
        row(i, makerspace_id=1, kind=module.KIND, ended_at=None, started_at=at, machine_id=i)
        for i, at in enumerate(started, 1)])
    logs = [row(i, makerspace_id=1, action="devices.adapter_safety_failed", created_at=at,
                meta={"step": module.FAILED_STEP, "machine_id": i}) for i, at in enumerate(started, 1)]
    logs[3].created_at = started[3] - timedelta(microseconds=1)  # a failure of before this tag-out
    table(patch, AuditLog, *logs)
    held = []
    patch.setattr(module, "lock_tenant", nothing)
    patch.setattr(module, "_machine", lambda pk: NS(pk=pk))
    patch.setattr(module, "open_tagout", lambda machine: NS())
    patch.setattr(module, "hold_machine", lambda machine, actor, since: held.append((machine.pk, since)))
    invoke(1, case.now)
    assert held == [(2, started[1]), (3, started[2])], (case.name, held)


def _access_lists(case, patch, module):
    for step, valid in zip(STEPS, (False, False, True)):  # a list counts while it still has time left
        until = case.now + step
        table(patch, module.AdapterAccessCache,
              row(1, binding=NS(machine_id=4), entry_count=2, expires_at=until),
              row(2, binding=NS(machine_id=4), entry_count=0, expires_at=case.now + timedelta(days=1)))
        yield until if valid else None


def offline_until(invoke, case, patch):
    from apps.devices import tagout_hold as module
    for wanted in _access_lists(case, patch, module):
        assert invoke(4, case.now) == wanted, case.name


def offline_until_shown(invoke, case, patch):
    from apps.devices import tagout_hold
    from apps.machines import views_tagout as module
    freeze(case, patch)
    patch.setattr(module, "runtime_active", lambda app: True)
    for wanted in _access_lists(case, patch, tagout_hold):
        assert invoke(NS(pk=4)) == wanted, case.name


def _action(case, module, done_at=None):
    incident = NS(status=sorted(module.Incident.OPEN_STATUSES)[0], makerspace=NS())
    return row(1, done_at=done_at, assignee_id=5, assignee=NS(), due_date=case.date, incident=incident,
               incident_id=2, makerspace_id=1)


def follow_up_sent(invoke, case, patch):
    from apps.maintenance.incidents import action_notices as module
    patch.setattr(module, "override_for", lambda **kw: nullcontext())
    patch.setattr(module, "local_link", lambda *a: "https://example.test/admin/incidents")
    patch.setattr(module, "fanout", lambda **kw: "sent")
    assert invoke(_action(case, module), module.DUE) == "sent", case.name
    for step in STEPS:  # any stamp of completion ends the follow-up, whenever it was made
        assert invoke(_action(case, module, case.now + step), module.DUE) is None, (case.name, step)


def follow_up_eligible(invoke, case, patch):
    from apps.maintenance.incidents import action_notices as module, scope
    patch.setattr(module.rbac, "scope_notification_policy", lambda rows, **kw: rows)
    patch.setattr(scope, "can_triage", lambda *a: True)
    patch.setattr(scope, "incidents_on", lambda space: True)

    def ask(action, revision):
        table(patch, module.IncidentAction, action)
        return invoke(NS(makerspace_id=1, makerspace=NS(), source_id=1, audience="requester", event=module.DUE, recipient_id=5,
                         revision=revision))

    action = _action(case, module)
    revision = module._version(action, module.DUE)
    assert ask(action, revision) is True, case.name
    for step in STEPS:
        assert ask(_action(case, module, case.now + step), revision) is False, (case.name, step)
    for moved in (-1, 1):  # a due date moved by a day makes the queued reminder stale
        later = _action(case, module)
        later.due_date = case.date + timedelta(days=moved)
        assert ask(later, revision) is False, (case.name, moved)


def reminder_subject(invoke, case, patch):
    from apps.maintenance import reminders as module
    due = case.date
    rows = Rows(row(1, trigger="calendar", next_due=due), row(2, trigger="usage", next_due=due))
    patch.setattr(module, "schedules", lambda space: rows)
    assert invoke(NS(), f"1:{due.isoformat()}").pk == 1, case.name
    for moved in (-1, 1):
        assert invoke(NS(), f"1:{(due + timedelta(days=moved)).isoformat()}") is None, (case.name, moved)
    assert invoke(NS(), f"2:{due.isoformat()}") is None and invoke(NS(), f"1:{due:%Y%m%d}") is None, case.name


CASES = dict((
    case_of("devices.tagout_hold", "_hold_jobs", called_back_jobs),
    case_of("devices.tagout_hold", "_queue_stop", queued_stop),
    case_of("devices.tagout_hold", "hold_machine", held_machine),
    case_of("devices.tagout_hold", "retry_failed_holds", retried_holds),
    case_of("devices.tagout_hold", "offline_access_until", offline_until),
    case_of("machines.views_tagout", "_offline_access_until", offline_until_shown),
    case_of("maintenance.incidents.action_notices", "_notify", follow_up_sent),
    case_of("maintenance.incidents.action_notices", "eligible", follow_up_eligible),
    case_of("maintenance.reminders", "_reminder_schedule", reminder_subject),
))
