"""The server command tells the operator which counts are not zero after a move (B08-r3 F3). No database."""
import io
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from apps.tenant_migration.import_report_lines import report_lines

DELETED = {"record": "boxes.QrCode", "deleted_record": "makerspaces.MemberCard", "count": 1}


@pytest.mark.parametrize("report,said", [
    ({}, []),
    ({"deleted_record_references": [], "unresolved_audit_meta_ids": 0}, []),
    ({"deleted_record_references": [DELETED]},
     ["1 reference named records that were not in the archive, so it leads nowhere here.",
      "- 1 from boxes.QrCode to makerspaces.MemberCard."]),
    ({"deleted_record_references": [DELETED, {**DELETED, "count": 2}], "unresolved_audit_meta_ids": 4},
     ["3 references named records that were not in the archive, so they lead nowhere here.",
      "- 1 from boxes.QrCode to makerspaces.MemberCard.", "- 2 from boxes.QrCode to makerspaces.MemberCard.",
      "4 ids inside the audit history could not be matched to a record, so they are kept as the old server's number."]),
])
def test_one_line_for_each_count_above_zero(report, said):
    assert list(report_lines(report)) == said


def test_the_command_prints_them_after_the_import(tmp_path, monkeypatch):
    archive, out = tmp_path / "move.tar.age", io.StringIO()
    archive.write_bytes(b"sealed")
    job = SimpleNamespace(
        materialization_report={"deleted_record_references": [DELETED]},
        target_makerspace=SimpleNamespace(name="Moved", slug="moved", lifecycle_state="active"))
    monkeypatch.setattr("apps.accounts.models.User.objects", SimpleNamespace(
        filter=lambda **_kwargs: SimpleNamespace(first=lambda: object())))
    monkeypatch.setattr("apps.tenant_migration.selfhost_move_import.import_selfhost_move", lambda *_a, **_k: job)
    call_command("import_portable_tenant_dump", "--archive", str(archive), "--sha256", "0" * 64, "--actor-id", "1",
                 stdout=out)
    imported, counted, kind = out.getvalue().splitlines()
    assert "Imported Moved as /moved" in imported
    assert counted == "1 reference named records that were not in the archive, so it leads nowhere here."
    assert kind == "- 1 from boxes.QrCode to makerspaces.MemberCard."
