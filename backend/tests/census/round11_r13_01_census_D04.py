"""Round 13 shard 01 (decisions 832, 898): telemetry retention, usage buckets and the report-schedule claim - stored-instant ``liveness`` rows.

Same probe clocks and tenant-per-check discipline as the round-12 shards (``end - 1us``, ``end``, ``end + 1us``; a fresh tenant per check). Every window is an
ELAPSED duration, never a calendar day:

* ``purge_login_security_telemetry``  an ``IPAutoBlock`` goes 7 elapsed days after ``blocked_until`` and each django-axes row 30 elapsed days after ``attempt_time``
  (all strict ``<``: a row stays AT the cutoff)
* ``telemetry.flush_usage_observations``  a Redis minute bucket is persisted once its minute is strictly before the current UTC minute (the epoch minute, no calendar)
* ``report_schedule_services.run_report_schedules``  a schedule is claimed (``last_run_at`` stamped) once ``next_run_at <= now`` (inclusive)
"""
import json
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, effect
from tests.census.scenarios_census_D04 import key

DAY, MINUTE = timedelta(days=1), timedelta(minutes=1)
_BLOCK = make("apps.accounts.models.IPAutoBlock", "blocked_until", ip_key=lambda tenant, value: uuid4().hex, network="203.0.113.0/24")
_ATTEMPT = make("axes.models.AccessAttempt", "attempt_time", username=lambda tenant, value: uuid4().hex[:20], ip_address="203.0.113.7")
_FAILURE = make("axes.models.AccessFailureLog", "attempt_time", username=lambda tenant, value: uuid4().hex[:20], ip_address="203.0.113.7")
_ACCESS = make("axes.models.AccessLog", "attempt_time", username=lambda tenant, value: uuid4().hex[:20], ip_address="203.0.113.7")
_PURGE = ((_BLOCK, "due_lt", 7 * DAY), (_ATTEMPT, "due_lt", 30 * DAY), (_FAILURE, "due_lt", 30 * DAY), (_ACCESS, "due_lt", 30 * DAY))


def _purge(invoke, tenant, at, row):
    invoke()


class _Redis:
    """The three Redis verbs ``flush_usage_observations`` uses, over a dict of hashes."""

    def __init__(self, hashes):
        self.hashes = hashes

    def scan_iter(self, match):
        prefix = match.rstrip("*")
        return [name for name in list(self.hashes) if name.startswith(prefix)]

    def renamenx(self, source, target):
        if target in self.hashes:
            return False
        self.hashes[target] = self.hashes.pop(source)
        return True

    def hgetall(self, name):
        return self.hashes[name]

    def delete(self, *names):
        for name in names:
            self.hashes.pop(name, None)


def _client(tenant, value):
    from apps.apiclients.models import ApiClient
    from tests.census.round11_mk_world_census_D04 import fill
    return fill(ApiClient, tenant.ctx, client_id=uuid4().hex, client_type="signed", is_active=True)


def _bucket(row, at):
    """The client's observation, stored in a Redis bucket of the minute ``end - 1 min`` (``at`` is end +/- 1us or end)."""
    from apps.apiclients.telemetry import KEY_PREFIX, SIGNED_KIND
    minute = row.last_bucket_minute
    name = f"{KEY_PREFIX}:{SIGNED_KIND}:{minute:%Y%m%d%H%M}"
    payload = json.dumps({"timestamp": minute.isoformat(), "resolved_ip": "203.0.113.9"})
    return name, {row.client_id: payload}


def _usage(invoke, tenant, at, row):
    from apps.apiclients.models import ApiClient
    name, hashes = _bucket(row, at)
    invoke(now=at, redis_client=_Redis({name: hashes}))
    return [row.pk] if ApiClient.objects.get(pk=row.pk).last_seen_at is not None else []


def _usage_row(tenant, value):
    row = _client(tenant, value)
    row.last_bucket_minute = value.replace(second=0, microsecond=0)
    return row


def _schedule(tenant, value):
    from apps.operations.models_report_schedules import ReportSchedule
    from tests.census.round11_mk_world_census_D04 import fill
    space = tenant.space
    space.enabled_modules = sorted(set(space.enabled_modules) | {"reports"})
    space.save(update_fields=["enabled_modules"])
    return fill(ReportSchedule, tenant.ctx, report_key="census-no-such-report", next_run_at=value, is_active=True)


def _claimed(invoke, tenant, at, row):
    from apps.operations.models_report_schedules import ReportSchedule
    with mock.patch("apps.operations.report_schedule_services._skip_reason", lambda schedule, definition: None):
        invoke(now=at, limit=50)  # why a schedule is skipped is not under test: only when a due one is claimed
    return [row.pk] if ReportSchedule.objects.get(pk=row.pk).last_run_at is not None else []


_L, _A, _R = "accounts.tasks_login_security", "apiclients.telemetry", "operations.report_schedule_services"
CASES = {
    key(_L, "purge_login_security_telemetry"): liveness(key(_L, "purge_login_security_telemetry"), _PURGE, effect(_purge, None),
                                                        scoped=False, per_probe=True),
    key(_A, "flush_usage_observations"): liveness(key(_A, "flush_usage_observations"), ((_usage_row, "due_lte", MINUTE),), _usage,
                                                  scoped=False, per_probe=True),
    key(_R, "run_report_schedules"): liveness(key(_R, "run_report_schedules"), ((_schedule, "due_lte", ZERO),), _claimed,
                                              scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
