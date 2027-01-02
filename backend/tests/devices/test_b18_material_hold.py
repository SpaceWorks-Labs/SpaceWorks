"""backend-B18 r3 F6: a held device report names the unrecorded material, and applying it is a choice."""
from types import SimpleNamespace

import pytest

from apps.devices import serializers_printers, services_printer_apply as apply
from apps.devices.errors_printers import PrinterConflict


def test_applying_needs_the_material_recorded_or_expressly_waived(monkeypatch):
    audits = []
    monkeypatch.setattr(apply, "awaits_staff_price", lambda _: True)
    monkeypatch.setattr(apply, "record_audit", lambda *args, **kwargs: audits.append(args[1]))
    job, request = SimpleNamespace(outcome="completed", pk=3), SimpleNamespace(makerspace=None)
    with pytest.raises(PrinterConflict, match="Record the member's reported material"):
        apply._require_material_settled(None, job, request, False)
    assert audits == []
    apply._require_material_settled(None, job, request, True)
    assert audits == ["machine_service.reported_material_waived"]


@pytest.mark.parametrize("state,outcome,reason", [
    ("needs_review", "completed", "material_unconfirmed"), ("needs_review", "failed", ""), ("applied", "completed", "")])
def test_the_job_row_says_why_it_waits(monkeypatch, state, outcome, reason):
    monkeypatch.setattr(serializers_printers, "awaits_staff_price", lambda _: True)
    row = SimpleNamespace(state=state, outcome=outcome, service_request_id=1, service_request=None)
    assert serializers_printers.review_reason(row) == reason
