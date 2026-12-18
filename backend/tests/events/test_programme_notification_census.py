"""G10: descriptor/media coverage, real source producers, independent mail and quiet hours."""
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace
import pytest
from django.utils import timezone
from apps.integrations.notification_catalog import FEATURE_EVENTS
from apps.integrations.notification_catalog_programme_updates import DESCRIPTORS, PROGRAMME_UPDATES, GALLERY_EVENTS
from apps.integrations.email_templates_registry import get_entry
from apps.integrations.messaging.projections import PROJECTION_KEYS, render_sms
from apps.integrations.models import NotificationPreference as Matrix
from apps.integrations.models_contract import NotificationEnvelope, NotificationDelivery
from apps.integrations.notification_resolution import resolve
from apps.integrations.notification_personal_quiet import until, defer
from apps.integrations.notification_sources import source_eligible, render
from apps.notifications.models_preferences import NotificationPreference
from tests.events.staged_forms.conftest import stage_env, definition, participant  # noqa: F401
from tests.events.staged_forms.test_inline_submission import outer

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def test_every_new_key_has_qualified_descriptor_editable_copy_and_explicit_media():
    from apps.makerspaces.settings_authority_registry import setting_keys
    assert {"notifications.template." + event for event in PROGRAMME_UPDATES} <= set(setting_keys("events"))
    assert set(PROGRAMME_UPDATES) <= set(FEATURE_EVENTS["events"])
    assert {item["event"] for item in DESCRIPTORS} == set(PROGRAMME_UPDATES)
    for item in DESCRIPTORS:
        entry = get_entry("events", "requester", item["event"])
        assert entry is not None
        assert entry.default_subject and entry.default_text
        assert item["rooms"] is False
        assert item["unsupported_reason"] == "private_programme_notice"
        assert item["timing"] == "immediate"
        projection = PROJECTION_KEYS.get(("events", item["event"], "member"))
        if item["event"] in GALLERY_EVENTS:
            assert item["media"] == ("in_app",)
            assert projection is None
        else:
            assert projection == ("makerspace.name",)
            assert render_sms("events", item["event"], "member", {"makerspace.name": "Workshop"})


def test_stage_activation_produces_owner_mail_without_inbox_and_honours_event_optout(stage_env, settings):
    from apps.events.staged_forms.stage_workflow import activate_locked
    from apps.events.staged_forms.trigger_service import Participant
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    env = stage_env
    registration, application = participant(env)
    env.owner.email = "stage-notice@example.test"
    env.owner.save(update_fields=["email"])
    env.owner.email_verified_at = timezone.now()
    env.owner.save(update_fields=["email_verified_at"])
    env.owner.refresh_from_db()
    assert (env.owner.email, env.owner.email_verified_at is not None) == ("stage-notice@example.test", True)
    env.space.enabled_modules = sorted(set(env.space.enabled_modules) | {"email"})
    env.space.save(update_fields=["enabled_modules"])
    Matrix.objects.update_or_create(makerspace=env.space, feature="events", channel="email", defaults={"enabled": True})
    form = definition(env)
    with outer(env) as (event, locks):
        assignment = activate_locked(definition=form, subject=Participant(event, env.owner.pk, registration, application), locks=locks)
    notice = NotificationEnvelope.objects.get(source_kind="event.stage_form", source_id=str(assignment.pk), event="stage_form.opened")
    assert notice.recipient_id == env.owner.pk
    assert source_eligible(notice) is True
    assert [target.channel for target in resolve(notice)] == ["email"]
    assert "answer" not in notice.context
    NotificationPreference.objects.create(makerspace=env.space, user=env.owner, category="events", channels=["email"],
        email_fallback=False, event_overrides={"stage_form.opened": False})
    assert resolve(notice) == []


def test_role_decision_uses_private_template_and_retry_deduplicates(settings):
    from tests.events.programme.contributions.helpers import setup_shift
    from apps.events.contributions.role_notices import emit_role_locked
    from apps.integrations.models_email import EmailTemplate
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _, _, _, users, roles, _ = setup_shift(settings)
    emit_role_locked(row=roles[0], action="role.approve")
    emit_role_locked(row=roles[0], action="role.approve")
    notice = NotificationEnvelope.objects.get(source_kind="events.role_assignment", event="role.approve")
    assert notice.recipient_id == users[0].pk
    assert source_eligible(notice) is True
    EmailTemplate.objects.create(makerspace=space, stream="events", audience="requester", key="role.approve",
        subject="Private contribution update", text_body="Sign in to review the contribution.")
    assert render(notice)["text"] == "Sign in to review the contribution."
    assert NotificationEnvelope.objects.filter(source_kind="events.role_assignment").count() == 1


def test_personal_quiet_hours_defer_sms_but_not_inbox_or_security(monkeypatch, settings):
    from tests.events.programme.contributions.helpers import setup_shift
    from apps.events.contributions.role_notices import emit_role_locked
    from apps.integrations.notification_outbox import ready
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _, _, _, users, roles, _ = setup_shift(settings)
    emit_role_locked(row=roles[0], action="role.approve")
    notice = NotificationEnvelope.objects.get(source_kind="events.role_assignment")
    now = datetime(2026, 11, 16, 23, tzinfo=dt_timezone.utc)
    monkeypatch.setattr(timezone, "now", lambda: now)
    NotificationPreference.objects.create(makerspace=space, user=users[0], category="events", channels=["in_app", "sms"],
        quiet_hours={"start": "22:00", "end": "08:00", "timezone": "UTC"})
    assert until(notice, "sms", now) == datetime(2026, 11, 17, 8, tzinfo=dt_timezone.utc)
    assert until(notice, "in_app", now) is None
    assert ready(notice, now) is True
    delivery = NotificationDelivery.objects.create(makerspace=space, envelope=notice, channel="sms", target_key="sms")
    assert defer(delivery.pk) is True
    delivery.refresh_from_db()
    assert (delivery.attempt_count, delivery.next_attempt_at) == (0, now + timedelta(hours=9))
    security = SimpleNamespace(source_kind="accounts.authority_medium", stream="account", event="access_restricted")
    assert until(security, "sms", now) is None
    held = NotificationDelivery.objects.create(makerspace=space, envelope=notice, channel="native_push",
        target_key="native_push", state="held", last_error="unknown_provider_outcome")
    preference = NotificationPreference.objects.get(makerspace=space, user=users[0], category="events")
    preference.quiet_hours = {}
    preference.save(update_fields=["quiet_hours"])
    from apps.integrations.notification_personal_quiet import release
    release(space, user_id=users[0].pk, category="events")
    assert defer(delivery.pk) is False
    delivery.refresh_from_db(); held.refresh_from_db()
    assert (delivery.attempt_count, delivery.next_attempt_at) == (0, None)
    assert (held.state, held.last_error) == ("held", "unknown_provider_outcome")


def test_quiet_hours_api_roundtrip_and_hostile_timezone_exact_refusal():
    from tests.notifications.test_security_money_preferences import world
    space, _, client, url = world()
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events"})
    space.save(update_fields=["enabled_modules"])
    Matrix.objects.update_or_create(makerspace=space, feature="events", channel="email", defaults={"enabled": True})
    schedule = {"start": "22:00", "end": "08:00", "timezone": "Asia/Kolkata"}
    response = client.put(url, {"preferences": [{"category": "events", "channels": ["email"], "quiet_hours": schedule}]}, format="json")
    assert response.status_code == 200, response.data
    assert next(row for row in response.data["preferences"] if row["category"] == "events")["quiet_hours"] == schedule
    response = client.put(url, {"preferences": [{"category": "events", "channels": ["email"],
        "quiet_hours": {**schedule, "timezone": "../../invalid"}}]}, format="json")
    assert response.status_code == 400
    assert response.data["preferences"][0]["quiet_hours"][0].code == "invalid"


def test_gallery_publication_and_real_consent_withdrawal_are_owner_inbox_only(settings):
    from apps.events.judging.models_results import JudgingNotice
    from apps.events.judging.provider_notices import deliver
    from apps.events.submissions.gallery_consent_workflow import withdraw
    from tests.events.route_helpers_cx11a_a2 import staff_world, command
    from tests.events.test_gallery_routes_cx11a_a2 import gallery
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _, _, rows = staff_world(False)
    publication, _, consent, _ = gallery(rows)
    notice = JudgingNotice.objects.create(event=rows["event"], kind="gallery_published",
        source_id=publication.pk, revision=publication.version)
    deliver(notice.pk); deliver(notice.pk)
    published = NotificationEnvelope.objects.filter(source_kind="events.gallery", event="gallery_published")
    expected = set(consent.team.memberships.filter(state="active").values_list("member_id", flat=True))
    assert set(published.values_list("recipient_id", flat=True)) == expected
    assert published.count() == len(expected)
    assert all(source_eligible(row) for row in published)
    assert all("answer" not in row.context and "artifact" not in row.context for row in published)
    owner = rows["membership"].user
    result = withdraw(rows["event"].pk, consent.team_id, actor=owner, data=command(consent.version, scope="all"))
    assert result["state"] == "withdrawn"
    # Boundary.on_commit delivery belongs to the runner's transaction. Drain the
    # durable notice explicitly here, then assert replay creates no second intent.
    withdrawal = JudgingNotice.objects.get(event=rows["event"], kind="gallery_withdrawn")
    deliver(withdrawal.pk); deliver(withdrawal.pk)
    assert all(source_eligible(row) is False for row in published)
    withdrawn = NotificationEnvelope.objects.filter(source_kind="events.gallery", event="gallery_withdrawn")
    assert set(withdrawn.values_list("recipient_id", flat=True)) == expected
    assert withdrawn.count() == len(expected)
    assert all(source_eligible(row) for row in withdrawn)
