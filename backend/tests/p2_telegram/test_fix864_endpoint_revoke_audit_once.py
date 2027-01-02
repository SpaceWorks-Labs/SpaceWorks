"""REVIEW-864 / D03-R6 part 1: a revoke that loses the conditional UPDATE must not write a second audit row.

``revoke`` flips ``revoked_at`` only while it is null, but used to audit unconditionally, so a double submit or a
duplicate provider stop event recorded ``notification.endpoint_revoked`` twice for one revocation. The second call
here holds the stale in-memory endpoint, exactly as the loser of a concurrent revoke does.
"""
import pytest
from django.db import transaction

from apps.audit.models import AuditLog
from apps.integrations.notification_proofs import revoke
from apps.tenant_migration.gate_runtime import tenant_write

from .test_delivery import linked  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db


def test_a_stale_second_revoke_writes_no_second_audit(linked):  # noqa: F811
    stale = linked.endpoint
    with tenant_write(stale.makerspace_id), transaction.atomic():
        revoke(stale, actor=None)
    with tenant_write(stale.makerspace_id), transaction.atomic():
        revoke(stale, actor=None)
    stale.refresh_from_db()
    assert stale.revoked_at is not None and stale.verification_state == "revoked"
    assert AuditLog.objects.filter(action="notification.endpoint_revoked").count() == 1
