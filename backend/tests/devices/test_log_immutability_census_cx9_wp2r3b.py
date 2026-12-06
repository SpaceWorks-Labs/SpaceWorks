"""All actual device append-only log tables, every column, both raw SQL verbs, exact SQLSTATE."""
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from django.db import DatabaseError, connection, transaction
from django.db.models import BinaryField, JSONField

from apps.devices.models import DeviceEvent
from tests.devices.census_support_cx9_wp2r3b import rows
from tests.parity_0120.adapter_api.adapter_case import adapter_case, plain_member
from tests.parity_0120.secfix_a.test_f3_log_triggers import _logs

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]


def changed(field, value):
    if isinstance(field, JSONField):
        return {"forged": "雪"}
    if isinstance(field, BinaryField):
        return bytes(32)
    if field.is_relation:
        key = field.target_field
        return uuid4() if key.get_internal_type() == "UUIDField" else int(value or 0) + 100000
    if isinstance(value, UUID) or field.get_internal_type() == "UUIDField":
        return uuid4()
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, (date, datetime)):
        return value + timedelta(days=1)
    if value is None:
        kind = field.get_internal_type()
        if kind in {"DateTimeField", "DateField"}:
            from django.utils import timezone
            return timezone.now()
        if "Integer" in kind:
            return 1
    return "x" if value != "x" else "y"


def test_every_real_append_only_device_log_column_refuses_raw_update_and_delete_without_rewriting_history():
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL trigger SQLSTATE")
    case = adapter_case("r3b-log-census")
    member = plain_member("r3b-log-member", case["space"])
    saved = list(_logs(case, member=member).values())
    saved.append(DeviceEvent.objects.filter(device=case["device"]).order_by("pk").first())
    assert all(row is not None for row in saved)
    # Census the LIVE database triggers, not a guessed list of model names or migration text.
    with connection.cursor() as cursor:
        cursor.execute("""SELECT DISTINCT c.relname FROM pg_trigger t
            JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_proc p ON p.oid = t.tgfoid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE NOT t.tgisinternal AND n.nspname = current_schema()
              AND c.relname LIKE 'devices_%%' AND p.proname LIKE '%%append_only%%'""")
        tables = {row[0] for row in cursor.fetchall()}
    assert tables == {row._meta.db_table for row in saved}, "Every new append-only table needs an actual saved-row case"
    before = rows()
    quote = connection.ops.quote_name
    for row in saved:
        model = type(row)
        for field in model._meta.concrete_fields:
            value = changed(field, getattr(row, field.attname))
            prepared = field.get_db_prep_save(value, connection=connection)
            with pytest.raises(DatabaseError) as caught, transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(f"UPDATE {quote(model._meta.db_table)} SET {quote(field.column)} = %s "
                        f"WHERE {quote(model._meta.pk.column)} = %s", [prepared, row.pk])
            # requirements.txt uses psycopg2; diagnostics also work with psycopg3.
            assert caught.value.__cause__.diag.sqlstate == "P0001", (model._meta.label, field.name)
        with pytest.raises(DatabaseError) as caught, transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(f"DELETE FROM {quote(model._meta.db_table)} WHERE {quote(model._meta.pk.column)} = %s", [row.pk])
        assert caught.value.__cause__.diag.sqlstate == "P0001", model._meta.label
    assert rows() == before
