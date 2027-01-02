from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from django.utils import translation

from apps.hosting_requests import notifications
from apps.hosting_requests.exceptions import HostingRequestConflict
from config.locale_resolution import locale_for
from tests.hosting_requests.helpers import RESOLVE, anonymous, invited_row

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]


def test_hosting_mail_translates_subject_and_body_in_the_platform_locale(monkeypatch, django_capture_on_commit_callbacks):
    locales, calls = [], []

    def translate(message):
        locales.append(translation.get_language())
        return message

    def dispatch(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(status="sent")

    monkeypatch.setattr(notifications, "gettext", translate)
    monkeypatch.setattr(notifications, "dispatch_email", dispatch)
    row = SimpleNamespace(pk=1, applicant_email="applicant@example.test", space_name="Harbour {Lab}",
                          changes_note="Add your {hours}.", invite_note="Bring a {friend}.",
                          invite_expires_at=datetime(2027, 1, 1, 12, tzinfo=timezone.utc))
    with translation.override("fr"):
        with django_capture_on_commit_callbacks(execute=True):
            notifications.schedule_verify(row, "verify-test-token")
            notifications.schedule_changes_requested(row, "resubmit-test-token")
        link, status = notifications.send_invitation(row, "invite-test-token", "Harbour {Club}")
        assert translation.get_language() == "fr"

    assert set(locales) == {locale_for()}
    assert [call["subject"] for call in calls] == [
        "Confirm your Space Works hosting request", "Changes requested on your hosting request",
        "Harbour {Club} invited you to host your makerspace on Space Works",
    ]
    assert all(call["persist_body"] is False for call in calls)
    assert notifications.status_link("verify-test-token") in calls[0]["text_body"]
    assert row.space_name not in calls[0]["text_body"]
    assert f"What to change: {row.changes_note}" in calls[1]["text_body"]
    assert notifications.status_link("resubmit-test-token") in calls[1]["text_body"]
    assert (link, status) == (notifications.invite_link("invite-test-token"), "sent")
    assert f"Open the invitation: {link}" in calls[2]["text_body"]
    assert f"Their note: {row.invite_note}" in calls[2]["text_body"]


def test_hosting_invitation_fallback_and_default_conflict_copy():
    _, token = invited_row()
    response = anonymous().post(RESOLVE, {"token": token}, format="json")
    assert response.status_code == 200
    assert response.data["inviter_name"] == "A Space Works community"

    conflict = HostingRequestConflict()
    assert (conflict.status_code, conflict.detail["code"]) == (409, "invalid_transition")
    assert conflict.detail["detail"] == "This hosting request cannot make that change in its current state."
