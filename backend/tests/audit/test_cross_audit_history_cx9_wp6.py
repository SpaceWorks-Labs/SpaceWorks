"""Append-only database fences preserve MACed history independently of source switches."""
import pytest
from django.db import InternalError, connection, transaction

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.audit.verification import verify_audit_mac
from apps.core.db import sqlstate
from tests.audit_mac_helpers import make_space, make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_audit]


@pytest.mark.parametrize("operation", ["orm_update", "orm_delete", "sql_update", "sql_delete"])
def test_database_refuses_history_mutation_and_preserves_exact_mac_and_metadata(operation):
    space, actor = make_space("wp6-audit-fence"), make_user("wp6-audit-actor")
    row = record(actor, "wp6.history", makerspace=space, target=space,
        meta={"label": "ورشة 🔧", "quantity": 1})
    before = AuditLog.objects.filter(pk=row.pk).values().get()
    count = AuditLog.objects.count()
    with pytest.raises(InternalError) as error:
        with transaction.atomic():
            if operation == "orm_update":
                AuditLog.objects.filter(pk=row.pk).update(action="wp6.forged")
            elif operation == "orm_delete":
                AuditLog.objects.filter(pk=row.pk).delete()
            else:
                statement = ("UPDATE audit_auditlog SET action = 'wp6.forged' WHERE id = %s"
                             if operation == "sql_update" else "DELETE FROM audit_auditlog WHERE id = %s")
                with connection.cursor() as cursor:
                    cursor.execute(statement, [row.pk])
    assert sqlstate(error.value) == "P0001"
    verb = "UPDATE" if operation.endswith("update") else "DELETE"
    assert str(error.value).splitlines()[0] == f"append-only/immutable table: {verb} not allowed"
    assert AuditLog.objects.filter(pk=row.pk).values().get() == before
    assert AuditLog.objects.count() == count
    row.refresh_from_db()
    assert verify_audit_mac(row) is True


def test_source_switch_off_and_restore_keeps_the_same_authenticated_history():
    space, actor = make_space("wp6-audit-source"), make_user("wp6-audit-source-actor")
    row = record(actor, "wp6.history", makerspace=space, target=space, meta={"count": 7})
    before = AuditLog.objects.filter(pk=row.pk).values().get()
    modules = list(space.enabled_modules)
    for installed in (False, True):
        space.enabled_modules = modules if installed else []
        space.save(update_fields=["enabled_modules"])
        row.refresh_from_db()
        assert AuditLog.objects.filter(pk=row.pk).values().get() == before
        assert verify_audit_mac(row) is True
