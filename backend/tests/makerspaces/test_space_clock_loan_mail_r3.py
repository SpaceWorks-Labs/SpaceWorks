"""Loan mails give the due time on the space's clock with the zone named."""
from datetime import datetime, timezone as dt_timezone
from types import SimpleNamespace

import pytest

from apps.hardware_requests.models import HardwareRequest
from apps.integrations import email_templates
from apps.makerspaces.models import Makerspace

# 12:30 UTC on 20 December is 6 p.m. in Kolkata.
DUE = datetime(2026, 12, 20, 12, 30, tzinfo=dt_timezone.utc)


class _NoRows:
    def filter(self, **_lookups):
        return self

    def first(self):
        return None


@pytest.fixture
def no_own_templates(monkeypatch):
    monkeypatch.setattr(email_templates.EmailTemplate, "objects", _NoRows())
    monkeypatch.setattr(email_templates, "override_for", lambda **_kwargs: __import__("contextlib").nullcontext())


def _space():
    return Makerspace(name="Lab", slug="lab", timezone="Asia/Kolkata")


def _request():
    return HardwareRequest(id=7, makerspace=_space(), status="issued", return_due_at=DUE)


def _context():
    request = SimpleNamespace(id=7, status="issued", return_due_at=DUE, rejection_reason="")
    return {"request": request, "makerspace": SimpleNamespace(name="Lab"), "items": []}


@pytest.mark.parametrize("key", ["request_accepted", "request_issued", "return_reminder"])
def test_the_shipped_loan_mails_name_the_spaces_clock(no_own_templates, key):
    text = email_templates.render(_space(), "hardware", "requester", key, _context())["text_body"]
    assert "6 p.m." in text and "IST" in text and "12:30" not in text


def test_a_spaces_own_date_filter_is_on_its_clock_too():
    from apps.integrations.sandbox_templates import render_tenant
    from apps.makerspaces.local_time import space_clock

    with space_clock(_space()):
        text = render_tenant('{{ request.return_due_at|date:"d M H:i T" }}', _context())
    assert text == "20 Dec 18:00 IST"


def test_the_staff_summary_names_the_zone(monkeypatch):
    from apps.hardware_requests import staff_notifications

    monkeypatch.setattr(staff_notifications, "requester_label", lambda *_args, **_kwargs: "Asha")
    summary = staff_notifications._staff_summary(_request())
    assert "6 p.m. IST" in summary and "+00:00" not in summary
