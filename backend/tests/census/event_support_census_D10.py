"""Real event constructors and exact projections; no authority or gate doubles."""
from types import SimpleNamespace
from uuid import uuid4

from apps.audit.models import AuditLog
from apps.events.hackathons import admission_stages
from apps.events.hackathons.admission_models import HackathonConfig
from apps.events.models_commands import EventCommandReceipt
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_event
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.census.support_census_D10 import snapshot


def world():
    space = live_space("d10-generated-" + uuid4().hex[:12], MODULE_KEYS)
    actor = make_staff(space, username="d10-generated-manager-" + uuid4().hex[:12])
    event = make_event(space, registration_audience="accounts", registration_requires_approval=True)
    HackathonConfig.objects.create(event=event, enabled=True)
    w = SimpleNamespace(space=space, actor=actor, event=event)
    # Prepare via the real source boundary before any measured refusal, including
    # account/key readiness. No test holds its locks while sending HTTP.
    audits, receipts = AuditLog.objects.count(), EventCommandReceipt.objects.count()
    operation = command(0, name="Initial review")
    w.stage = admission_stages.create(event_id=event.pk, actor=actor, data=operation)
    row = w.stage
    assert (row.state, row.version, row.position, row.name, row.created_by_id) == (
        "draft", 1, 1, "Initial review", actor.pk)
    assert type(row).objects.filter(event=event).count() == 1
    assert_audit(audits, w, row, "event.admission_stage.created", {
        "event_id": event.pk, "stage_id": row.pk, "position": 1,
        "reviews_per_application": 1, "blind": False})
    assert EventCommandReceipt.objects.count() == receipts + 1
    receipt = EventCommandReceipt.objects.get(event=event, actor=actor, operation_uuid=operation["operation_id"])
    assert receipt.response_reference == {"kind": "admission_stage", "id": row.pk, "status": 201,
                                          "input_sha256": receipt.request_sha256}
    after = snapshot()
    assert admission_stages.create(event_id=event.pk, actor=actor, data=operation).pk == row.pk
    assert snapshot() == after
    return w


def command(version, **values):
    return {"operation_id": uuid4(), "expected_version": version, **values}


def actions_since(offset):
    return list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[offset:])


def assert_audit(offset, w, row, action, meta):
    logs = list(AuditLog.objects.order_by("pk")[offset:])
    assert [(item.action, item.actor_id, item.makerspace_id, item.target_type, item.target_id, item.meta)
            for item in logs] == [(action, w.actor.pk, w.space.pk, row._meta.label_lower, str(row.pk), meta)]


def assert_other_models_unchanged(before, *labels):
    after = snapshot()
    assert {key: value for key, value in after.items() if key not in labels} == {
        key: value for key, value in before.items() if key not in labels}


def assert_receipt(w, operation, row, before_count, *, admission):
    assert EventCommandReceipt.objects.count() == before_count + 1
    receipt = EventCommandReceipt.objects.get(event=w.event, actor=w.actor, operation_uuid=operation["operation_id"])
    reference = receipt.response_reference
    if admission:
        assert reference == {"kind": "admission_stage", "id": row.pk, "status": 200,
                             "input_sha256": receipt.request_sha256}
    else:
        assert reference == {"model": row._meta.label_lower, "id": row.pk, "status": 200}
    assert len(receipt.request_sha256) == 64
