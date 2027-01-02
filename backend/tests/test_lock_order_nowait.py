"""A contended PII fence is a busy row to both tenant-lock helpers."""

import psycopg2
import pytest
from django.db import connection, transaction

from apps.core.db import sqlstate
from apps.core.lock_order import lock_domain_parent, lock_makerspace
from apps.encryption.write_fence import GLOBAL_LOCK_NAMESPACE, TENANT_LOCK_NAMESPACE, PiiFenceBusy
from apps.events.models import Event
from tests.return_helpers import make_space


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("tenant_fence", [False, True])
@pytest.mark.parametrize("domain_parent", [False, True])
def test_nowait_surfaces_pii_fence_contention_as_a_busy_row(tenant_fence, domain_parent):
    space = make_space("busy-pii-fence")
    key = (TENANT_LOCK_NAMESPACE, space.pk) if tenant_fence else (GLOBAL_LOCK_NAMESPACE, 0)

    def acquire():
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '1s'")
            if domain_parent:
                return list(lock_domain_parent((space.pk,), Event.objects.none(), role="lock_only", nowait=True))
            return lock_makerspace(space.pk, role="lock_only", nowait=True).pk

    holder = psycopg2.connect(**connection.get_connection_params())
    try:
        with holder.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", key)
        with pytest.raises(PiiFenceBusy) as busy:
            acquire()
        assert sqlstate(busy.value) == "55P03"
    finally:
        holder.close()

    assert acquire() == ([] if domain_parent else space.pk)
