"""E: an unattended printer result that cannot be applied tells the machine's managers once."""

import pytest
from rest_framework.exceptions import ValidationError

from apps.devices import services_printer_apply
from apps.devices.services_printer_apply import apply_report, report_result
from apps.notifications.models_inbox import NotificationInboxRow
from tests.devices.printer_helpers import printer_case, result_payload

pytestmark = pytest.mark.django_db
EVENT = "devices.printer_result_needs_review"


def _refuse(*args, **kwargs):
    raise ValidationError("no stock")


def _rows(case):
    return NotificationInboxRow.objects.filter(makerspace=case["space"], event=EVENT)


def _notifications_on(case):
    space = case["space"]
    space.enabled_modules = sorted(set(space.enabled_modules) | {"notifications"})
    space.save(update_fields=["enabled_modules"])


def test_a_failed_automatic_apply_tells_the_machine_managers_once(monkeypatch, django_capture_on_commit_callbacks):
    case = printer_case("e-parked", auto=True, leased=True)
    _notifications_on(case)
    monkeypatch.setattr(services_printer_apply.workflow, "complete", _refuse)
    with django_capture_on_commit_callbacks(execute=True):
        job = report_result(case["principal"], case["job"].pk, result_payload(case))
    assert job.state == "needs_review"
    row = _rows(case).get(user_id=case["actor"].pk)
    assert row.feature == "devices"
    assert row.link.endswith(f"/admin/machines/{case['machine'].machine_type_id}/settings")
    told = _rows(case).count()
    with django_capture_on_commit_callbacks(execute=True):
        apply_report(case["principal"], case["job"].pk)  # already parked: not said again
    assert _rows(case).count() == told


def test_the_adapter_path_leaves_the_notice_to_its_own_sender(monkeypatch, django_capture_on_commit_callbacks):
    case = printer_case("e-adapter", auto=True, leased=True)
    _notifications_on(case)
    monkeypatch.setattr(services_printer_apply.workflow, "complete", _refuse)
    monkeypatch.setattr(services_printer_apply, "notify_parked", lambda *args: pytest.fail("sent twice"))
    from apps.devices.services_printer_reports import claim_result
    claim_result(case["principal"], case["job"].pk, result_payload(case))
    with django_capture_on_commit_callbacks(execute=True):
        assert apply_report(case["principal"], case["job"].pk, tell_staff=False).state == "needs_review"
    assert not _rows(case).exists()
