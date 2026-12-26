"""backend-reds-2-r2 F2: the staff answer carries why the export was prepared. No database."""
from types import SimpleNamespace

from apps.admin_api import privacy_export_reason
from apps.admin_api.views_member_privacy_requests import StaffDataExportStateSerializer


def test_the_reason_comes_from_that_exports_own_audit_row(monkeypatch):
    asked = {}

    class Rows:
        def filter(self, **kwargs):
            asked.update(kwargs)
            return SimpleNamespace(values_list=lambda *_, **__: SimpleNamespace(first=lambda: {"reason": "Asked by e-mail"}))

    monkeypatch.setattr(privacy_export_reason, "AuditLog", SimpleNamespace(objects=Rows()))
    assert privacy_export_reason.prepared_reason("space", SimpleNamespace(pk="j1")) == "Asked by e-mail"
    assert asked == {"makerspace": "space", "action": "subject_export.prepared_by_staff", "target_id": "j1"}
    assert privacy_export_reason.prepared_reason("space", None) == ""


def test_the_staff_answer_declares_the_reason():
    assert "latest_reason" in StaffDataExportStateSerializer().fields
