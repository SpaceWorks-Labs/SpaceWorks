"""Round 15 lane A shard 03 (decisions 760, 898): abandoned-upload claim, canonical receipt retention and the loan return reminders.

* ``evidence.abandoned_upload_state.claim``  a never-consumed upload is claimed for cleanup strictly AFTER the cutoff it is handed (``created_at < cutoff``)
* ``integrations.notification_retention.run_canonical_retention``  a processed ingress receipt is deleted once it is OLDER than RECEIPT_DAYS elapsed days (``processed_at < now - 30 d``)
* ``hardware_requests.services_return_reminders.run_return_reminders``  the full run (legacy pass + ladder) reminds an issued loan of a space without a loan policy once
  ``return_due_at <= now`` (inclusive); the reminder claim (``return_reminder_sent_at``) is the oracle (same world as round 12 shard 05); its Celery wrapper and Beat entry are credited through it
"""
from datetime import timedelta

from tests.census.round11_r14_world_census_D04 import born
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, effect, loan
from tests.census.scenarios_census_D04 import key

_UNCONSUMED = born("apps.evidence.models.EvidencePhoto", "created_at", evidence_type="issue", consumption_state="unconsumed")
_RECEIPT = make("apps.integrations.models_cutover.NotificationIngress", "processed_at", state="processed", protection_applied=True)


def _due(tenant, value):
    return loan(tenant, value, field="return_due_at")


def _claimed(invoke, tenant, at, row):
    got = invoke(row.pk, makerspace_id=row.makerspace_id, cutoff=at, now=at)
    return {row.pk} if got is not None else set()


def _deleted(invoke, tenant, at, row):
    from apps.integrations.models_cutover import NotificationIngress
    invoke()
    return set() if NotificationIngress.objects.filter(pk=row.pk).exists() else {row.pk}


def _reminders(invoke, tenant, at, row):
    invoke(now=at, limit=200)


def _reminded(row):
    return row.return_reminder_sent_at is not None


def _beat_of_thin_task(task, function_key):
    """The family credits a Beat entry only through its task FUNCTION row; this task is not an operation, so credit the Beat key through the same two reviewed adapters."""
    def run(scenario, patch):
        import tests.census.registry_census_D04 as registry
        from tests.census.adapters import d04_delegation as delegation
        from tests.census.adapters.d04_family import beat_adapter, delegation_adapter
        found = delegation.thin_wrapper(function_key)
        assert found is not None, function_key
        assert delegation.beat_function(task) == function_key, task
        assert found.target in registry.CASES, (task, found.target)
        delegation_adapter(found)(scenario, patch)
        beat_adapter(task, function_key)(scenario, patch)
    return run


_S, _R, _H = "evidence.abandoned_upload_state", "integrations.notification_retention", "hardware_requests.services_return_reminders"
_RETENTION_DAYS = timedelta(days=30)
CASES = {
    key(_S, "claim"): liveness(key(_S, "claim"), ((_UNCONSUMED, "due_lt", ZERO),), _claimed, scoped=False, per_probe=True),
    key(_R, "run_canonical_retention"): liveness(key(_R, "run_canonical_retention"), ((_RECEIPT, "due_lt", _RETENTION_DAYS),), _deleted,
                                                 scoped=False, per_probe=True),
    "beat::apps.integrations.tasks_messaging.canonical_retention_task": _beat_of_thin_task(
        "apps.integrations.tasks_messaging.canonical_retention_task", "apps/integrations/tasks_messaging.py::canonical_retention_task"),
    key(_H, "run_return_reminders"): liveness(key(_H, "run_return_reminders"), ((_due, "due_lte", ZERO),), effect(_reminders, _reminded),
                                              scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES) - {"beat::apps.integrations.tasks_messaging.canonical_retention_task"}
