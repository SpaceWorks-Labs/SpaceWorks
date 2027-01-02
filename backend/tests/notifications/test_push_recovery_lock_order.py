from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.notifications.envelope_push_leases import claim
from apps.notifications.models_push import MemberPushDelivery
from apps.notifications.tasks import sweep_member_push
from tests.notifications.test_support_m1b import push_case  # noqa: F401


@pytest.mark.django_db(transaction=True)
def test_push_recovery_locks_single_route_envelope_before_delivery(push_case):
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row-lock SQL required")
    parent = push_case.prepare()
    child_row = MemberPushDelivery.objects.create(envelope_delivery=parent, push_device=push_case.device)
    parent.single_route = True
    parent.save(update_fields=["single_route"])
    target = MemberPushDelivery.objects.filter(pk=child_row.pk)
    token = claim(target)
    assert token is not None
    target.update(lease_until=timezone.now() - timedelta(seconds=1))
    statements = []

    def capture(execute, sql, params, many, context):
        # The RLS wrapper can prefix a bound statement with session settings.
        statement = sql.rsplit("; ", 1)[-1]
        if 'FROM "integrations_notificationenvelope"' in statement and "FOR NO KEY UPDATE" in statement:
            statements.append("envelope lock")
        elif 'FROM "integrations_notificationdelivery"' in statement and "FOR NO KEY UPDATE" in statement:
            statements.append("delivery lock")
        elif statement.startswith('UPDATE "notifications_memberpushdelivery"'):
            statements.append("child hold")
        elif statement.startswith('UPDATE "integrations_notificationdelivery"'):
            statements.append("delivery hold")
        return execute(sql, params, many, context)

    with connection.execute_wrapper(capture):
        assert sweep_member_push() == {"enqueued": 0, "skipped": 0, "failed": 0}

    assert statements == ["envelope lock", "delivery lock", "child hold", "delivery hold"]
    parent.refresh_from_db()
    child_row.refresh_from_db()
    assert (parent.state, parent.last_error, parent.retryable, parent.next_attempt_at) == (
        "held", "ambiguous_timeout", False, None,
    )
    assert (child_row.status, child_row.last_error, child_row.lease_token) == (
        "held", "unknown_provider_outcome", token,
    )
    push_case.parent_queue.assert_not_called()
