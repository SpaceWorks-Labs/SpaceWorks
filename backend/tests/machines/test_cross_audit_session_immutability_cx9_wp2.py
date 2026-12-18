"""PostgreSQL refuses session/usage/amendment/audit rewrites with exact SQLSTATE."""
from datetime import timedelta

import pytest
from django.db import DatabaseError, connection, transaction

from apps.audit.models import AuditLog
from apps.machines import sessions_service as service
from apps.machines.models import MachineSession, MachineSessionAmendment, MachineUsageEntry
from apps.payments.models import Payment
from tests.machines.session_helpers import session_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]


@pytest.mark.parametrize("kind", ["session", "amendment", "usage", "audit"])
@pytest.mark.parametrize("verb", ["UPDATE", "DELETE"])
def test_session_history_rejects_every_raw_rewrite_and_keeps_money_exact(kind, verb):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL immutability triggers")
    w = session_world("wp2-session-immutable")
    row = service.start(w.machines[0], w.member, actor=w.member, source="member_qr")
    service.stop(row, actor=None, reason="closing", at=row.started_at + timedelta(minutes=30))
    service.amend(row, w.staff, minutes=15, reason="Actual duration")
    service.confirm(row, w.staff)
    rows = {"session": (MachineSession, row.pk, "duration_minutes", 99),
        "amendment": (MachineSessionAmendment, MachineSessionAmendment.objects.get(session=row, kind="correct").pk, "minutes", 99),
        "usage": (MachineUsageEntry, MachineUsageEntry.objects.get(machine=row.machine, source="session").pk, "duration_minutes", 99),
        "audit": (AuditLog, AuditLog.objects.get(makerspace=w.space, action="machine_session.started").pk, "action", "forged")}
    models = (MachineSession, MachineSessionAmendment, MachineUsageEntry, Payment, AuditLog)
    before = [list(model.objects.order_by("pk").values()) for model in models]
    model, pk, field, value = rows[kind]
    table = model._meta.db_table
    sql = f'DELETE FROM "{table}" WHERE id = %s'
    params = [pk]
    if verb == "UPDATE":
        sql = f'UPDATE "{table}" SET "{field}" = %s WHERE id = %s'
        params = [value, pk]
    with pytest.raises(DatabaseError) as caught, transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
    cause = caught.value.__cause__
    assert getattr(cause, "sqlstate", getattr(cause, "pgcode", None)) == "P0001"
    assert [list(model.objects.order_by("pk").values()) for model in models] == before
    assert list(AuditLog.objects.filter(makerspace=w.space, action__startswith="machine_session.")
        .order_by("pk").values_list("action", flat=True)) == ["machine_session.started", "machine_session.auto_stopped",
        "machine_session.amended", "machine_session.confirmed", "machine_session.charge_raised"]
