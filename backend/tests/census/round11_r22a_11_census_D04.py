"""Round 22A shard 11 (decisions 627, 760, 898): operational failure escalation and the outbox processed stamp.

An incident is ESCALATED when it has stayed open for the escalation duration (an ELAPSED window, default 24 h, never a tenant day). The incident row is an append-only audit entry, so its ``created_at`` is set by
opening it by the audit clock; the proof then asks the real functions at ``created_at + escalation - 1us / 0 / + 1us`` (an elapsed window, so the scenario calendar cannot move it).

* ``operation_failure_policy.observe``  a repeat failure queues the escalation notice once ``now - opened.created_at >= escalation`` (inclusive)
* ``operation_failure_policy.sweep``    the scheduled sweep escalates an unrecovered incident from ``created_at <= now - escalation`` (inclusive)
* ``notification_outbox.mark_processed`` ``processed_at`` is the clock (a stored instant, never compared)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

ZERO = timedelta()


def _k(module, name):
    return key(module, name)


def _escalation():
    from apps.integrations.operational_notice_settings import timing
    return timing()[1]


def _opened():
    """A fresh platform incident; its append-only audit ``created_at`` is whatever the audit clock stamped, so the probes are placed RELATIVE to it."""
    from apps.audit.models import AuditLog
    from apps.integrations.operation_failure_policy import observe
    integration = "census-" + uuid4().hex[:10]
    incident = observe(integration=integration, kind="k")
    return integration, incident, AuditLog.objects.get(pk=incident.pk).created_at


def _escalated(incident):
    from apps.audit.models import AuditLog
    return AuditLog.objects.filter(action="operations.failure_alerted", meta__incident_id=incident.pk, meta__escalation=True).exists()


def observe_case(invoke, case, patch):
    due = _escalation()
    for offset, escalated in ((-EDGE, False), (ZERO, True), (EDGE, True)):
        integration, incident, opened = _opened()
        assert not _escalated(incident), case.name
        freeze(patch, opened + due + offset)
        invoke(integration=integration, kind="k")
        assert _escalated(incident) is escalated, (case.name, offset)  # inclusive: open for exactly the escalation window


def sweep_case(invoke, case, patch):
    due = _escalation()
    for offset, escalated in ((-EDGE, False), (ZERO, True), (EDGE, True)):
        _, incident, opened = _opened()
        freeze(patch, opened + due + offset)
        invoke()
        assert _escalated(incident) is escalated, (case.name, offset)


def mark_processed(invoke, case, patch):
    from apps.integrations.models_contract import NotificationEnvelope
    end = case.bounds[1]
    world = mk_world(case)
    envelope = fill(NotificationEnvelope, world.ctx, makerspace=world.space, recipient=world.member, feature="census", event="e", audience="member", source_kind="census",
                    dedup_key="r22a-" + uuid4().hex, processed_at=None)
    freeze(patch, end)
    invoke(envelope)
    assert NotificationEnvelope.objects.get(pk=envelope.pk).processed_at == end, case.name  # stored as the clock


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


CASES = dict((
    _case("integrations.operation_failure_policy", "observe", observe_case),
    _case("integrations.operation_failure_policy", "sweep", sweep_case),
    _case("integrations.notification_outbox", "mark_processed", mark_processed),
))
DATABASE_CASES = set(CASES)
