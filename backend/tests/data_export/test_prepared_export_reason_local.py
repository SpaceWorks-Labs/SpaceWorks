"""backend-reds-2-r2 F2: the staff answer carries why the export was prepared. No database."""
from types import SimpleNamespace

import pytest

from apps.accounts import pii_presentation
from apps.admin_api import privacy_export_reason
from apps.admin_api.views_member_privacy_requests import StaffDataExportStateSerializer


SPACE, JOB = SimpleNamespace(pk=7), SimpleNamespace(pk="j1", requested_by_id=3)


@pytest.fixture
def asked(monkeypatch):
    asked = {}

    class Rows:
        def filter(self, **kwargs):
            asked.update(kwargs)
            return SimpleNamespace(values_list=lambda *_, **__: SimpleNamespace(first=lambda: {"reason": "Asked by e-mail"}))

    monkeypatch.setattr(privacy_export_reason, "AuditLog", SimpleNamespace(objects=Rows()))
    return asked


def test_the_reason_comes_from_that_exports_own_audit_row(asked, monkeypatch):
    monkeypatch.setattr(pii_presentation, "is_platform_superadmin", lambda _viewer: False)  # staff of the space
    assert privacy_export_reason.prepared_reason("staff", SPACE, JOB) == "Asked by e-mail"
    assert asked == {"makerspace": SPACE, "action": "subject_export.prepared_by_staff", "target_id": "j1"}
    assert privacy_export_reason.prepared_reason("staff", SPACE, None) == ""


@pytest.mark.parametrize("spaces, people, read", [((), (), False), ((8,), (4,), False), ((7,), (), True), ((), (3,), True)])
def test_a_platform_administrator_needs_a_window_for_the_reason(asked, monkeypatch, spaces, people, read):
    """aud-security-3 L1: somebody typed it about this person."""
    monkeypatch.setattr(pii_presentation, "is_platform_superadmin", lambda _viewer: True)
    monkeypatch.setattr(pii_presentation, "_scopes", lambda _viewer: (frozenset(spaces), frozenset(people)))
    reason = privacy_export_reason.prepared_reason("operator", SPACE, JOB)
    assert reason == ("Asked by e-mail" if read else pii_presentation.MASK)


def test_the_staff_answer_declares_the_reason():
    assert "latest_reason" in StaffDataExportStateSerializer().fields
