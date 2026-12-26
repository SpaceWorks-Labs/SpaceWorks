from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.db import connection
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup.cloud_continuity import operation_guard
from apps.backup.managed.models import ManagedCaptureState
from apps.integrations.reminder_kinds import PAYMENT_SOURCE
from apps.operations.cloud_jobs.cancellation import DECISION, cancel, describe
from tests.integrations.reconciliation_helpers import account, delivery, space
from tests.tenant_migration.source_gate_helpers import make_actor


@pytest.mark.django_db(transaction=True)
def test_drained_cancellation_locks_single_route_envelope_before_delivery(settings):
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row-lock SQL required")
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    actor = make_actor("cancel-delivery")
    now = timezone.now()
    row = delivery(space("cancel-routed-delivery"), account("cancel-delivery-member"), state="held",
        single_route=True, attempt_count=1, ambiguous_count=1, claim_until=now, next_attempt_at=now)
    row.envelope.source_kind = PAYMENT_SOURCE
    row.envelope.save(update_fields=["source_kind"])
    ManagedCaptureState.objects.update_or_create(pk=1, defaults={
        "paused_by": uuid4(), "paused_at": now - timedelta(minutes=2),
        "drain_until": now - timedelta(minutes=1),
    })
    evidence = {**describe(actor, "personal", row.pk), "decision": DECISION}
    statements = []

    def capture(execute, sql, params, many, context):
        if 'FROM "integrations_notificationenvelope"' in sql and "FOR NO KEY UPDATE" in sql:
            statements.append("envelope lock")
        elif 'FROM "integrations_notificationdelivery"' in sql and "FOR UPDATE" in sql:
            statements.append("delivery lock")
        elif sql.startswith('UPDATE "integrations_notificationdelivery"'):
            statements.append("delivery cancellation")
        return execute(sql, params, many, context)

    with operation_guard(Mock(spec=["assert_valid"])), connection.execute_wrapper(capture):
        assert cancel(actor, evidence) == "operator_cancelled_unknown"

    assert statements == ["envelope lock", "delivery lock", "delivery cancellation"]
    row.refresh_from_db()
    assert (row.state, row.last_error, row.retryable) == ("skipped", "operator_cancelled_unknown", False)
    assert (row.claim_until, row.next_attempt_at) == (None, None)
    assert (row.attempt_count, row.ambiguous_count) == (1, 1)
    audit = AuditLog.objects.get(action="cloud.delivery_cancelled", target_id=str(row.pk))
    assert audit.meta["status"] == "operator_cancelled_unknown"
