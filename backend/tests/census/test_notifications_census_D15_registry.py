"""Live event/preference/template joins. A frozen row set detects drift both ways."""
import ast
from pathlib import Path

import pytest

from apps.integrations.notification_catalog import (
    DEFAULT_CHANNEL_STATE, FEATURE_EVENTS, PLATFORM_EVENTS, PLATFORM_OPERATOR_EVENTS,
)
from apps.integrations.notification_policy_support import descriptors
from tests.census.test_notifications_census_D15_source import assert_exact

pytestmark = pytest.mark.area_notifications
HERE = Path(__file__).parent


def reviewed_events():
    rows = []
    for path in sorted(HERE.glob("test_notifications_census_D15_events_*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8-sig")).body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "EVENTS" for t in node.targets):
                rows.extend(ast.literal_eval(node.value))
    assert len(rows) == len(set(rows)), "duplicate reviewed event"
    return set(rows)


def live_events():
    return {(str(feature), event) for feature, events in FEATURE_EVENTS.items() for event in events} | {
        ("platform", key) for key in PLATFORM_EVENTS} | {("operator", key) for key in PLATFORM_OPERATOR_EVENTS}


def test_every_live_event_has_exactly_one_reviewed_disposition_and_stale_rows_fail():
    assert_exact(dict.fromkeys(live_events()), dict.fromkeys(reviewed_events()))
    assert sum(len(events) for events in FEATURE_EVENTS.values()) == len({
        (feature, event) for feature, events in FEATURE_EVENTS.items() for event in events})


def test_every_feature_has_a_complete_boolean_channel_default_policy():
    from apps.integrations.notification_enums import NotificationChannel
    assert set(DEFAULT_CHANNEL_STATE) == set(FEATURE_EVENTS)
    for feature, row in DEFAULT_CHANNEL_STATE.items():
        assert set(row) == set(NotificationChannel.values), feature
        assert all(type(value) is bool for value in row.values()), feature


@pytest.mark.django_db
def test_every_event_is_a_personal_choice_or_an_explicit_locked_platform_exception():
    from apps.accounts.models import User
    from apps.integrations.notification_event_preferences import choices, platform_choices
    from apps.integrations.security_purpose import ALERT_EVENTS
    from tests.return_helpers import make_space
    space = make_space("d15-preference-census")
    user = User.objects.create_user(username="d15-preference-owner")
    exceptions = ALERT_EVENTS | {"security_account_locked"}
    for feature, events in FEATURE_EVENTS.items():
        result = {item["key"]: item for item in choices(space, user, feature)}
        assert set(result) == set(events) - (exceptions if feature == "api_access" else set())
    locked = {item["key"]: item for item in platform_choices(user) if item["mandatory"]}
    assert set(locked) == set(PLATFORM_EVENTS)
    for key in PLATFORM_EVENTS:
        assert (locked[key]["mandatory"], locked[key]["enabled"]) == (True, True), key
        assert locked[key]["reason"].strip(), key
    assert all(PLATFORM_EVENTS["account." + event]["mandatory"] for event in exceptions)


def test_reviewed_source_descriptors_have_live_source_adapters_and_no_stale_events():
    from apps.integrations.notification_catalog_programme_updates import DESCRIPTORS as programme
    from apps.integrations.notification_catalog_operations import DESCRIPTORS as operations
    from apps.integrations.notification_sources import SOURCES
    for category, rows in (("events", programme), ("api_access", operations)):
        for row in rows:
            assert row["source_kind"] in SOURCES, row
            if row.get("key", "").startswith("platform."):
                assert row["key"] in PLATFORM_OPERATOR_EVENTS, row
            else:
                assert row["event"] in FEATURE_EVENTS[category], row
            assert row["media"] and row["unsupported_reason"], row


def test_each_reviewed_programme_medium_has_private_copy_and_reviewed_text_projection():
    from apps.integrations.notification_catalog_programme_updates import DESCRIPTORS as programme
    from apps.integrations.email_templates_registry import get_entry, validate_email_template_strings
    from apps.integrations.messaging.projections import PROJECTION_KEYS, SMS_DEFAULT_TEXTS
    from apps.integrations.notification_sources import SOURCES
    for row in programme:
        entry = get_entry("events", "requester", row["event"])
        assert entry and entry.default_subject.strip() and entry.default_text.strip(), row
        validate_email_template_strings("events", "requester", row["event"],
            entry.default_subject, entry.default_text, entry.default_html)
        # The shared renderer selects programme copy before the source hook.
        # The companion parameterized test exercises every actual editor row.
        from apps.integrations.notification_catalog_programme_updates import descriptor
        assert descriptor(row["source_kind"], row["event"]) == row
        assert callable(SOURCES[row["source_kind"]].eligible), row
        assert row["rooms"] is False, row
        if set(row["media"]) & {"sms", "whatsapp"}:
            key = ("events", row["event"], "member")
            assert PROJECTION_KEYS[key] == ("makerspace.name",), row
            assert SMS_DEFAULT_TEXTS[key].strip(), row


def test_governance_support_preserves_wire_aliases_and_never_exposes_proof_templates():
    from apps.integrations.notification_catalog_governance import DESCRIPTORS, LIMIT_EVENTS, TEMPLATE_EVENTS
    keys = [row["key"] for row in DESCRIPTORS]
    assert len(keys) == len(set(keys))
    assert TEMPLATE_EVENTS == {row["event"] for row in DESCRIPTORS}
    assert {row["key"] for row in DESCRIPTORS if row["event"] not in LIMIT_EVENTS} <= set(PLATFORM_EVENTS)
    assert {row["key"] for row in DESCRIPTORS if row["event"] in LIMIT_EVENTS} == set(LIMIT_EVENTS)
    assert not TEMPLATE_EVENTS & {"hosting_request_verify", "hosting_invitation", "security_password_changed"}
    for row in DESCRIPTORS:
        assert row["rooms"] is False
        assert row["timing"] == "immediate"
        assert row["recipient_policy"] and row["unsupported_reason"]


def test_every_email_default_renders_in_every_configured_locale():
    from django.conf import settings
    from django.utils.translation import gettext, override
    from apps.integrations.email_templates_registry import iter_entries, validate_email_template_strings
    for locale, _ in settings.LANGUAGES:
        with override(locale):
            for (stream, audience, key), entry in iter_entries():
                subject, body = gettext(entry.default_subject), gettext(entry.default_text)
                assert subject.strip() and body.strip(), (locale, stream, audience, key)
                validate_email_template_strings(stream, audience, key, subject, body, gettext(entry.default_html))


def test_independent_operational_mail_has_a_template_for_every_supported_locale(monkeypatch):
    from types import SimpleNamespace
    from django.conf import settings
    from django.utils.translation import override
    from apps.integrations.notification_catalog_operations import DESCRIPTORS
    from apps.integrations.operational_notice_settings import render
    monkeypatch.setattr("apps.integrations.operational_notice_settings.current", lambda: {})
    receipt = SimpleNamespace(makerspace_id=None, meta={"threshold": 80, "quota_key": "sms", "period": "2026-11"})
    for locale, _ in settings.LANGUAGES:
        with override(locale):
            for row in DESCRIPTORS:
                message = render(receipt, row["event"])
                assert message["subject"].strip() and message["text"].strip(), (locale, row["key"])
