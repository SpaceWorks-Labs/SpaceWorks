"""Round 11 round-8 shard 06 (decision 832): one-row-per-function retention / validity predicates.

* ``cloud_jobs.journal.prune_tick_history``  deletes a FINISHED tick run older than the retention (``finished_at < now - 30d``):
  the stored instant is ``end - 30d`` (``lag``), so the three probes decide ``due_lt``; a still-running tick is never pruned
* ``accounts.security_alert_delivery.prepare``  a ``sending`` alert is deliverable while ``expires_at > now`` (``live_gt``);
  an already-used one never is
"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r8_world_census_D04 import ZERO, effect, liveness
from tests.census.scenarios_census_D04 import key

TICK_RETENTION = timedelta(days=30)


def _tick(tenant, value, *, status="completed"):
    from apps.operations.models_cloud_jobs import CloudTickRun
    finished = {"finished_at": value} if status == "completed" else {}
    return CloudTickRun.objects.create(status=status, started_at=value - timedelta(days=40), **finished)


def _running(tenant, value):
    return _tick(tenant, value, status="running")


def _prune(invoke, tenant, at, row):
    invoke()


def _alert(tenant, value, **extra):
    from apps.accounts.models import User
    from apps.accounts.models_login_risk import ALERT_KINDS, SecurityAlert
    User.objects.filter(pk=tenant.member.pk).update(email_verified_at=value - timedelta(days=1))
    values = {"user": tenant.member, "kind": ALERT_KINDS[0], "sent_at": value - timedelta(hours=1), "expires_at": value,
              "nonce_digest": uuid4().hex, "attempt_id": uuid4(), "delivery_state": "sending"}
    values.update(extra)
    return SecurityAlert.objects.create(**values)


def _used_alert(tenant, value):
    return _alert(tenant, value, used_at=value - timedelta(minutes=5))


def _prepare(invoke, tenant, at, row):
    log = SimpleNamespace(text_body="census", source_id=row.pk, source_metadata={"attempt_id": row.attempt_id},
                          recipient_id=row.user_id, to_email=row.user.email)  # mailed to the person's own address
    return [row.pk] if invoke(log) else []


_TABLE = (
    ("operations.cloud_jobs.journal", "prune_tick_history",
     ((_tick, "due_lt", TICK_RETENTION), (_running, "never", TICK_RETENTION)), effect(_prune),
     {"per_probe": True}),
    ("accounts.security_alert_delivery", "prepare",
     ((_alert, "live_gt", ZERO), (_used_alert, "never", ZERO)), _prepare, {}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, scoped=False, **_options)
DATABASE_CASES = set(CASES)
