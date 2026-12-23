"""backend-B21 suspicion 3: a refused public repair report does not use up the reporter's e-mail code."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory

from apps.hardware_requests import contact_verification
from apps.maintenance.repairs import views_public

BODY = {"contact_name": "Asha", "contact_email": "asha@example.test", "email_code": "123456",
        "loan_id": 8, "title": "Broken handle", "photos": []}


@pytest.fixture
def calls(monkeypatch):
    seen = []
    space = SimpleNamespace(pk=4)
    monkeypatch.setattr(views_public, "_space", lambda slug: space)
    monkeypatch.setattr(views_public, "_email_key", lambda space, email: "key")
    monkeypatch.setattr(views_public.PublicIssueReportView, "throttle_classes", [])
    monkeypatch.setattr(views_public.areas, "require", lambda space, area: None)
    monkeypatch.setattr(views_public, "report_subject", lambda space, data, **kw: ("loan", None, "machine", None))
    monkeypatch.setattr(views_public.photos, "validate", lambda space, photos, owner: [])
    monkeypatch.setattr(views_public.svc, "file_report", lambda space, **kw: (
        seen.append("filed"), SimpleNamespace(pk=1, state="reported"))[1])
    monkeypatch.setattr(contact_verification, "consume_code",
                        lambda space, email, code, *, spend=True: seen.append("spent" if spend else "checked"))
    return seen


def _post():
    request = APIRequestFactory().post("/", BODY, format="json")
    return views_public.PublicIssueReportView.as_view()(request, makerspace_slug="space")


def test_a_valid_report_checks_then_spends_the_code_then_files(calls):
    assert _post().status_code == 201
    assert calls == ["checked", "spent", "filed"]


def test_a_refused_photo_leaves_the_code_unspent(calls, monkeypatch):
    def refuse(*args):
        raise ValidationError({"photos": "Upload the photo again."})
    monkeypatch.setattr(views_public.photos, "validate", refuse)
    assert _post().status_code == 400
    assert calls == ["checked"]
