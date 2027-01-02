"""The step of ``backup.0034`` on ledger rows as 0.9.3 wrote them (PostgreSQL)."""
from importlib import import_module
from uuid import uuid4

import pytest
from django.db import DatabaseError, connection

from tests.account_split.test_p1_data_migration import historical_tables


@pytest.mark.django_db(transaction=True)
def test_slice_records_leave_the_ledger_and_the_main_record_stays(caplog):
    labels = ["backup.BackupArtifactLedger", "backup.BackupArtifactComponent"]
    with historical_tables([("backup", "0033_retire_backup_module")], labels) as old:
        component = old.get_model("backup", "BackupArtifactComponent")
        ledger = old.get_model("backup", "BackupArtifactLedger").objects.create(
            artifact_id=uuid4(), capture_id=uuid4(), archive_uuid_snapshot=uuid4(), outer_sha256="a" * 64,
            outer_manifest_sha256="b" * 64, format="spaceworks-lane-e-e3-compound-v1", outer_manifest={},
            frozen_promotion_snapshot={}, expected_size_bytes=1, staging_locator="s", final_locator="f")
        for kind, space in (("main", None), ("slice", 4), ("slice", 7)):
            component.objects.create(artifact_id=ledger.pk, component_id=uuid4(), kind=kind,
                                     makerspace_id_snapshot=space, ciphertext_path=f"{kind}-{space}",
                                     ciphertext_sha256="c" * 64, size_bytes=1)
        guards = import_module("apps.backup.migrations.0014_b1_artifact_ledger_guards").GUARDS
        start = guards.index("CREATE OR REPLACE FUNCTION backup_component_guard()")
        end = guards.index("CREATE OR REPLACE FUNCTION backup_component_recipient_guard()")
        with connection.cursor() as cursor:
            cursor.execute(guards[start:end])
        step = import_module("apps.backup.migrations.0034_main_component_only")
        with connection.schema_editor() as editor:
            step.remove_slice_records(old, editor)
        assert list(component.objects.values_list("kind", flat=True)) == ["main"]
        assert "Removed 2 per-space part record(s)" in caplog.text
        with pytest.raises(DatabaseError, match="cannot be deleted"):
            component.objects.all().delete()
