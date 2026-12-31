"""Lot D, shard 03: operator alerts, problem mail, reminder handover and dashboard limits, no database."""
import json
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.r40de_rows_census_D04 import Rows
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def _drain(seen):
    def pick(_result):
        got = list(seen)
        seen.clear()
        return got
    return pick


def clock_hour(case, patch):
    from apps.operations.cloud_jobs import rotation  # noqa: F401 (the module under test)
    end = case.bounds[1]
    hour = int(end.timestamp()) // 3600
    for at, wanted in ((end - EDGE, hour - 1), (end, hour), (end + EDGE, hour)):
        freeze(patch, at)
        yield (), {}, wanted, None


def seen_first(case, patch):
    from apps.operations import first_seen as module
    end = case.bounds[1]
    made = []
    kept = NS(name=module.PREFIX + "old", last_run_at=case.bounds[0])

    class Model:
        objects = Rows([kept])

        def __init__(self, name, last_run_at):
            self.name, self.last_run_at = name, last_run_at

    Model.objects.bulk_create = lambda rows, ignore_conflicts: made.extend((r.name, r.last_run_at) for r in rows)
    patch.setattr(module, "PeriodicTaskRun", Model)
    patch.setattr(Rows, "values_list", lambda self, *names: [(r.name, r.last_run_at) for r in self.rows])
    for at in _around(case):
        freeze(patch, at)
        wanted = {"old": case.bounds[0], "new": at}
        yield (["old", "new"],), {}, (wanted, [(module.PREFIX + "new", at)]), lambda got: (got, _drain(made)(got))
        yield (["new"], case.bounds[0]), {}, {"new": case.bounds[0]}, lambda got: (made.clear(), got)[1]


def stream_hint(case, patch):
    """A space's read rights are asked again from the instant thirty monotonic seconds have passed."""
    from apps.operations import live_scope
    patch.setattr(live_scope.rbac, "_is_superadmin", lambda actor: False)
    asked, clock = [], [100.0]
    patch.setattr(live_scope, "stream_areas", lambda actor, space: asked.append(clock[0]) or set())
    patch.setattr(live_scope, "time", NS(monotonic=lambda: clock[0]))
    patch.setattr(live_scope.areas, "areas_for_action", lambda kind: [])
    redact = live_scope.redactor_for(NS(pk=1))
    channel = live_scope._SPACE_PREFIX + "5"
    data = json.dumps({"actor_id": 2, "target_id": "x", "kind": "k"})
    for at in (100.0, 129.999, 130.0):
        clock[0] = at
        assert json.loads(redact(channel, data))["actor_id"] is None
    assert asked == [100.0, 130.0], (case.name, asked)
    yield (channel, "not json"), {}, "not json", None


def _redactor_case(scenario, patch):
    for _ in stream_hint(scenario, patch):
        pass


def task_series(case, patch):
    """No clock of its own: the last-run series is each row's stored instant, else when it was first seen."""
    from django.conf import settings
    from apps.operations import first_seen, metrics_ops
    from apps.operations.management.commands import run_scheduled_tasks
    from apps.operations.models_scheduling import PeriodicTaskRun
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full", raising=False)
    patch.setattr(run_scheduled_tasks, "SCHEDULED_TASKS", (("a", "p", 5), ("b", "p", 1)))
    ran, seen = case.bounds[0], case.bounds[1]
    patch.setattr(PeriodicTaskRun, "objects", Rows([NS(name="a", last_run_at=ran, last_error="")]))
    patch.setattr(first_seen, "first_seen", lambda keys: {name: seen for name in keys})
    gauges = []
    out = NS(gauge=lambda name, help_text, samples: gauges.append(samples))

    def pick(_result):
        got = [value for _labels, value in gauges[0]], [value for _labels, value in gauges[1]]
        gauges.clear()
        return got

    yield (out,), {}, ([int(ran.timestamp()), int(seen.timestamp())], [300, 60]), pick


def heartbeat_age(case, patch):
    from apps.integrations import worker_liveness
    from apps.operations import metrics_ops  # noqa: F401
    end = case.bounds[1]
    patch.setattr(worker_liveness, "worker_liveness", lambda: {"state": "live", "last_seen_at": end - HOUR})
    gauges = []
    out = NS(gauge=lambda name, help_text, samples: gauges.append(samples))
    for at, age in ((end - EDGE, 3599), (end, 3600), (end + EDGE, 3600)):
        freeze(patch, at)
        yield (out,), {}, age, lambda _r: (_drain(gauges)(_r)[1][0][1])


def running_since(case, patch):
    """A gap longer than thirty minutes means the server was off, and the run starts again."""
    from apps.operations import operator_alerts as module
    now = case.bounds[1]
    began = now - 2 * DAY
    store = {}
    patch.setattr(module, "_recovery", lambda: ("normal", 1))
    patch.setattr(module, "cache", NS(get=lambda k: store.get(k), set=lambda k, v, t: store.update({k: v}),
                                      delete=store.pop))
    off = module.OFF_FOR
    assert off == timedelta(minutes=30)
    for seen, wanted in ((now - off - EDGE, now), (now - off, began), (now - off + EDGE, began)):
        store[module.CLOCK_KEY] = {"since": began, "generation": "1", "seen": seen}
        yield (now,), {}, wanted, None


def scheduler_and_backup(case, patch):
    """Silent after two hours, and an overdue backup after thirty-six, both strictly."""
    from django.conf import settings
    from apps.backup.models import PlatformBackupSettings
    from apps.operations import operator_alerts as module
    now = case.bounds[1]
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "self_hosted", raising=False)
    silent, after = module.SILENT_AFTER, module.BACKUP_AFTER
    state = {}
    patch.setattr(module, "_running_since", lambda at: state["running"])
    patch.setattr(module, "PeriodicTaskRun", NS(objects=NS(filter=lambda **k: NS(
        aggregate=lambda **a: {"latest": state["latest"]}))))
    for running, success, latest, wanted in (
            (now - silent - EDGE, now - after - EDGE, now - silent - EDGE, ("overdue", "silent")),
            (now - silent - EDGE, now - after, now - silent, ("ok", "ok")),
            (now - silent, now - after - EDGE, now - DAY, ("ok", "ok")),
            (now - silent + EDGE, now - after - EDGE, now - DAY, ("ok", "ok"))):
        state.update(running=running, latest=latest)
        patch.setattr(PlatformBackupSettings, "objects", Rows([
            NS(pk=1, automatic_backups_enabled=True, last_success_at=success)]))
        yield (now,), {}, {"backup": wanted[0], "scheduler": wanted[1]}, None


def alert_claim(case, patch):
    """One instant claims the day, builds the mail and releases it again."""
    from apps.operations import operator_alerts as module
    seen = []
    patch.setattr(module, "_claim", lambda now: seen.append(("claim", now)) or True)
    patch.setattr(module, "_messages", lambda state: [])
    patch.setattr(module, "_release", lambda now: seen.append(("release", now)))
    for at in _around(case):
        freeze(patch, at)
        yield ({},), {}, [("claim", at), ("release", at)], _drain(seen)
        yield ({}, case.bounds[0]), {}, [("claim", case.bounds[0]), ("release", case.bounds[0])], _drain(seen)


def new_failure(case, patch):
    """A failure is new for twenty-four hours, unless something was delivered after it."""
    now = case.bounds[1]
    for failed, sent, wanted in ((now - DAY - EDGE, None, False), (now - DAY, None, False),
                                 (now - DAY + EDGE, None, True), (now - HOUR, now - HOUR, True),
                                 (now - HOUR, now - HOUR + EDGE, False), (None, None, False)):
        yield (failed, sent, now), {}, wanted, None


def warning_due(case, patch):
    """A warning is mailed once it has lasted six hours; "backups off" again after thirty days."""
    from apps.operations import problem_digest as module
    now = case.bounds[1]
    lasts, again = module.WARNING_LASTS, module.BACKUPS_OFF_AGAIN
    assert (lasts, again) == (timedelta(hours=6), timedelta(days=30))
    for since, wanted in ((now - lasts - EDGE, True), (now - lasts, True), (now - lasts + EDGE, False)):
        yield ("mail:", {"since": since, "told_at": None}, now), {}, wanted, None
    for told, wanted in ((now - again - EDGE, True), (now - again, True), (now - again + EDGE, False)):
        yield ("backup:", {"since": now - 90 * DAY, "told_at": told}, now), {}, wanted, None
        yield ("mail:", {"since": now - 90 * DAY, "told_at": told}, now), {}, False, None


def failed_mail(case, patch):
    """Mail that did not leave is tried again after one hour, not the next day."""
    from apps.integrations import email
    from apps.operations import problem_digest as module
    now = case.bounds[1]
    patch.setattr(module, "_groups", lambda results: {"k": {"error": ["e"], "warn": []}})
    patch.setattr(module, "_warnings", lambda groups, at: {"k": {}})
    patch.setattr(email, "email_enabled", lambda: True)
    patch.setattr(module, "recipients", lambda: [NS(email="a@x.test")])
    patch.setattr(module, "_claim", lambda at: True)
    patch.setattr(module, "_mail", lambda lines, people: 0)
    for at in _around(case):
        row = NS(name=module.MARKER, last_run_at=at)
        patch.setattr(module, "PeriodicTaskRun", NS(objects=Rows([row])))
        yield ([], at), {}, (0, at - timedelta(hours=23)), lambda got, row=row: (got, row.last_run_at)


def _reminder_world(patch, rows):
    from apps.operations import reminder_handover as module
    patch.setattr(module, "_reminders", lambda space: rows.filter(makerspace_id=space.pk))
    return module


def due_steps(case, patch):
    """A step is due from its reminder instant."""
    from apps.operations.models_reminders import ReminderSchedule
    now = case.bounds[1]
    state = ReminderSchedule.State.PENDING

    def row(pk, at, space=123):
        return NS(pk=pk, source="s", state=state, remind_at=at, makerspace_id=space)

    _reminder_world(patch, Rows([row(1, now - EDGE), row(2, now), row(3, now + EDGE), row(4, now - DAY, 999)]))
    yield (case.space(), NS(key="s"), now, 10), {}, [1, 2], None


def retry_later(case, patch):
    """The wait doubles from fifteen minutes, and the ninth failure closes the step."""
    from apps.operations.models_reminders import ReminderSchedule
    now = case.bounds[1]
    did = []
    module = None
    for attempts, wait, gave_up in ((0, 15, False), (1, 30, False), (7, 15 * 128, False), (8, 15 * 256, True)):
        row = NS(pk=1, state=ReminderSchedule.State.PENDING, attempts=attempts, remind_at=None, makerspace_id=123,
                 claim_token=None, claimed_at=None, save=lambda **k: None)
        module = _reminder_world(patch, Rows([row]))
        patch.setattr(module, "_reminder_write", lambda pk: nullcontext())
        patch.setattr(module, "lock_makerspaces", lambda *a, **k: None)
        patch.setattr(module, "_incident", lambda *a: None)
        patch.setattr(module, "complete_reminder", lambda **k: did.append(k["now"]))
        patch.setattr(module, "close_if_settled", lambda *a, **k: None)

        def pick(_result, row=row):
            return row.remind_at, _drain(did)(_result)

        yield (case.space(), NS(key="s"), 1, now), {}, \
            (now + timedelta(minutes=wait), [now] if gave_up else []), pick


def handed_day(case, patch):
    """A step completed in the last twenty-four hours counts; the edge itself does not."""
    from apps.operations.models_reminders import ReminderSchedule
    now = case.bounds[1]
    state = ReminderSchedule.State.COMPLETED

    def row(pk, done, space=123):
        return NS(pk=pk, source="s", state=state, completed_at=done, makerspace_id=space)

    _reminder_world(patch, Rows([row(1, now - DAY - EDGE), row(2, now - DAY), row(3, now - DAY + EDGE),
                                 row(4, now, 999)]))
    yield (case.space(), "s", now), {}, [3], lambda found: [r.pk for r in found]


def dashboard_instant(case, patch):
    from apps.operations import platform_dashboard as module
    patch.setattr(module, "platform_spaces", lambda: NS(values=lambda *a: []))
    patch.setattr(module, "servable_queryset", lambda spaces: NS(order_by=lambda *a: []))
    patch.setattr(module, "_usage_block", lambda live: ({}, []))
    patch.setattr(module, "_dashboard_summary", lambda now, *rest: now)
    for at in _around(case):
        freeze(patch, at)
        yield (), {}, at, None


CASES = register((
    ("operations.cloud_jobs.rotation", "hour", clock_hour),
    ("operations.first_seen", "first_seen", seen_first),
    ("operations.metrics_ops", "_scheduled_tasks", task_series),
    ("operations.metrics_ops", "_worker", heartbeat_age),
    ("operations.operator_alerts", "_running_since", running_since),
    ("operations.operator_alerts", "evaluate", scheduler_and_backup),
    ("operations.operator_alerts", "notify", alert_claim),
    ("operations.platform_checks", "_still_failing", new_failure),
    ("operations.platform_dashboard", "build_platform_dashboard", dashboard_instant),
    ("operations.problem_digest", "_is_due", warning_due),
    ("operations.problem_digest", "_send", failed_mail),
    ("operations.reminder_handover", "due_ids", due_steps),
    ("operations.reminder_handover", "keep_due", retry_later),
    ("operations.reminder_handover", "_completed_lately", handed_day),
))
CASES[key("operations.live_scope", "redactor_for.redact")] = _redactor_case
