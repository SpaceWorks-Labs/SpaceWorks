"""Policy readback, locked exceptions and wall-clock boundaries for G14."""
from datetime import datetime
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.integrations.notification_event_preferences import choices, validate
from apps.integrations.notification_personal_quiet import until
from apps.integrations.notification_policy_support import POLICY_VERSION
from tests.notifications.test_security_money_preferences import world

pytestmark = [pytest.mark.area_notifications]


@pytest.mark.django_db
def test_required_mail_is_locked_in_readback_and_optional_choices_stay_narrow():
    space, user, client, url = world()
    rows = {row["key"]: row for row in choices(space, user, "hardware_requests")}
    for event in ("return_reminder", "closed_with_issue"):
        assert (rows[event]["enabled"], rows[event]["mandatory"]) == (True, True)
        response = client.put(url, {"preferences": [{"category": "hardware_requests", "channels": [],
            "event_overrides": {event: False}}]}, format="json")
        assert response.status_code == 400
        assert response.data["preferences"][0]["non_field_errors"][0].code == "invalid"
    assert rows["return_due_changed"]["mandatory"] is False
    assert validate("hardware_requests", {"return_due_changed": False}) == {"return_due_changed": False}


@pytest.mark.django_db
def test_support_readback_is_versioned_and_never_promises_unproven_delivery():
    space, user, _, _ = world()
    rows = {row["key"]: row for row in choices(space, user, "api_access")}
    limit = rows["platform_limit.warning"]
    assert limit["sources"][0]["media"] == ("in_app",)
    assert limit["sources"][0]["rooms"] is False
    assert limit["support"]["version"] == POLICY_VERSION == 1
    assert limit["support"]["reviewed"] is True
    assert [row["channel"] for row in limit["support"]["channels"]] == ["in_app"]
    # A support record declares a medium, never source authority or endpoint proof.
    assert "eligible" not in limit["support"]["channels"][0]
    report = rows["scheduled_report"]
    assert report["support"]["reviewed"] is True
    assert report["support"]["reason"] == ""
    assert report["sources"][0]["source_kind"] == "operations.report_ready"
    assert report["sources"][0]["rooms"] is False
    assert all(row["reason"] == "source_and_recipient_proof_required"
               for row in report["support"]["channels"] if row["available"])


@pytest.mark.parametrize("instant,start,end,zone,expected", [
    ("2026-03-08T06:00:00+00:00", "00:00", "02:30", "America/New_York", "2026-03-08T07:30:00+00:00"),
    ("2026-11-01T04:30:00+00:00", "00:00", "01:30", "America/New_York", "2026-11-01T06:30:00+00:00"),
    ("2026-11-17T23:59:59+00:00", "22:00", "00:00", "UTC", "2026-11-18T00:00:00+00:00"),
    ("2026-11-18T00:00:00+00:00", "22:00", "00:00", "UTC", None),
    ("2026-11-17T22:00:00+00:00", "22:00", "08:00", "UTC", "2026-11-18T08:00:00+00:00"),
])
def test_personal_quiet_end_handles_gap_fold_midnight_and_equal_boundaries(monkeypatch, instant, start, end, zone, expected):
    saved = SimpleNamespace(quiet_hours={"start": start, "end": end, "timezone": zone})
    monkeypatch.setattr("apps.integrations.notification_personal_policy.preference_for", lambda *_: saved)
    monkeypatch.setattr("apps.integrations.quiet_hours.quiet_until", lambda *_: None)
    envelope = SimpleNamespace(source_kind="events.role_assignment", stream="events", event="role.approve",
        makerspace=SimpleNamespace(), recipient=SimpleNamespace(), feature="events")
    now = datetime.fromisoformat(instant)
    assert until(envelope, "sms", now) == (datetime.fromisoformat(expected) if expected else None)
    assert until(envelope, "in_app", now) is None


@pytest.mark.parametrize("event", ["security_login_new_device", "security_password_changed", "security_mfa_changed"])
def test_security_choices_cannot_enter_an_optional_event_override(event):
    with pytest.raises(ValidationError) as refused:
        validate("api_access", {event: False})
    assert refused.value.status_code == 400
    assert refused.value.detail[0].code == "invalid"
