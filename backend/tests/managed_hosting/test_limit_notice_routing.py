"""605(f)/608(4): optional summaries cannot spend or silence the quota sender."""
import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog, EmailTemplate, PlatformEmailSettings
from apps.integrations.operation_failure_policy import quota_warning
from apps.integrations.operation_failure_notifications import prepare
from apps.managed_hosting import limit_notices
from apps.notifications.models_inbox import NotificationInboxRow
from apps.notifications.models_preferences import NotificationPreference
from tests.makerspaces.l4_helpers import space_with_manager

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_platform]


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *_: None)
    space, manager = space_with_manager("d15-limit")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"notifications", "email"})
    space.save(update_fields=["enabled_modules"])
    manager.email_verified_at = timezone.now()
    manager.save(update_fields=["email_verified_at"])
    root = User.objects.create_superuser(username="d15-root", role="superadmin", email="root@example.test")
    return space, manager, root


def policy(value):
    row = PlatformEmailSettings.load()
    row.operational_notices = value
    row.full_clean()
    row.save(update_fields=["operational_notices"])


def test_threshold_and_refusal_share_one_full_notice_with_exact_current_recipients(world):
    space, manager, root = world
    other, foreign = space_with_manager("d15-other")
    policy({"templates": {"platform_limit.warning": {"subject": "Usage {threshold}%",
        "body": "{makerspace_name}: {quota_key} in {period}"}}})
    for level in (80, 80, 100, 100):
        limit_notices.notify_threshold(space, "boxes", "Boxes", level, level, "2026-11")
    limit_notices.notify_reached(space, "boxes", "2026-11", "Boxes")
    rows = NotificationInboxRow.objects.filter(makerspace=space)
    assert set(rows.values_list("user_id", "event")) == {
        (manager.pk, event) for event in (limit_notices.EVENT, limit_notices.WARNING_EVENT)
    } | {(root.pk, event) for event in (limit_notices.EVENT, limit_notices.WARNING_EVENT)}
    assert rows.count() == 4
    warning = rows.get(user=manager, event=limit_notices.WARNING_EVENT)
    assert (warning.title, warning.summary) == ("Usage 80%", f"{space.name}: boxes in 2026-11")
    assert rows.filter(user=foreign).count() == 0
    assert NotificationInboxRow.objects.filter(makerspace=other).count() == 0
    limit_notices.notify_reached(space, "boxes", "2026-12", "Boxes")
    assert rows.count() == 6
    root.access_status = "restricted"
    root.save(update_fields=["access_status"])
    assert [user.pk for user in limit_notices.recipients(space)] == [manager.pk]


def test_summary_narrowing_never_silences_independent_quota_mail(world):
    space, manager, root = world
    _, foreign = space_with_manager("d15-foreign-recipient")
    policy({"space_summaries": {str(space.pk): [foreign.pk]}})
    NotificationPreference.objects.create(makerspace=space, user=manager, category="api_access",
        channels=["in_app"], event_overrides={limit_notices.WARNING_EVENT: False})
    limit_notices.notify_threshold(space, "sms", "SMS", 80, 80, "2026-11")
    assert list(NotificationInboxRow.objects.filter(makerspace=space).values_list("user_id", flat=True)) == [root.pk]
    quota_warning(space, "sms", "2026-11", 80, 100)
    log = EmailLog.objects.get(source_kind="operations.attention")
    assert (log.recipient_id, log.makerspace_id, log.event) == (manager.pk, None, "quota_warning")
    # The personal summary opt-out is event-qualified; the mandatory quota sender is separate.
    assert prepare(log) is True
    assert EmailLog.objects.filter(recipient=foreign).count() == 0


def test_inbox_off_on_keeps_rows_and_email_80_100_latches_do_not_reset(world):
    space, manager, root = world
    space.enabled_modules = [key for key in space.enabled_modules if key not in {"notifications", "email"}]
    space.save(update_fields=["enabled_modules"])
    for used in (79, 80, 80, 100, 40, 100):
        quota_warning(space, "recipient_daily_limit", "2026-11", used, 100)
    limit_notices.notify_reached(space, "sms", "2026-11", "SMS")
    assert NotificationInboxRow.objects.filter(makerspace=space).count() == 0
    logs = EmailLog.objects.filter(source_kind="operations.attention")
    assert list(logs.values_list("recipient_id", "makerspace_id")) == [(manager.pk, None), (manager.pk, None)]
    assert [prepare(log) for log in logs] == [True, True]
    assert list(AuditLog.objects.filter(action="operations.quota_warning").order_by("pk")
        .values_list("meta__threshold", flat=True)) == [80, 100]
    space.enabled_modules.append("notifications")
    space.save(update_fields=["enabled_modules"])
    limit_notices.notify_reached(space, "sms", "2026-11", "SMS")
    assert set(NotificationInboxRow.objects.filter(makerspace=space).values_list("user_id", flat=True)) == {manager.pk, root.pk}
    space.enabled_modules.remove("notifications")
    space.save(update_fields=["enabled_modules"])
    assert NotificationInboxRow.objects.filter(makerspace=space).count() == 2


def test_zero_unlimited_and_new_period_have_exact_quota_receipts(world):
    space, manager, _ = world
    for limit in (None, -1):
        quota_warning(space, "unlimited", "2026-11", 1000, limit)
    quota_warning(space, "blocked", "2026-11", 0, 0)
    quota_warning(space, "blocked", "2026-11", 0, 0)
    quota_warning(space, "blocked", "2026-12", 0, 0)
    rows = AuditLog.objects.filter(action="operations.quota_warning").order_by("pk")
    assert list(rows.values_list("meta__quota_key", "meta__period", "meta__threshold")) == [
        ("blocked", "2026-11", 100), ("blocked", "2026-12", 100)]
    assert list(EmailLog.objects.filter(source_kind="operations.attention").values_list("recipient_id", flat=True)) == [manager.pk, manager.pk]


def test_tenant_quota_template_is_shared_by_email_and_optional_summary(world):
    space, manager, _ = world
    template = EmailTemplate(makerspace=space, stream="accounts", audience="staff", key="quota_warning",
        subject="Local quota", text_body="{{ makerspace.name }}: {{ threshold }}% {{ quota_key }} {{ period }}")
    template.full_clean(); template.save()
    quota_warning(space, "sms", "2026-11", 80, 100)
    log = EmailLog.objects.get(source_kind="operations.attention")
    assert prepare(log) is True
    limit_notices.notify_threshold(space, "sms", "SMS", 80, 80, "2026-11")
    inbox = NotificationInboxRow.objects.get(makerspace=space, user=manager)
    assert (inbox.title, inbox.summary) == (log._rendered_email.subject, log._rendered_email.text_body)


@pytest.mark.parametrize("kind", ["suspended", "unsuspended", "read_only", "read_only_lifted"])
def test_platform_control_transition_uses_custom_mail_to_its_exact_managers(world, kind, monkeypatch,
        django_capture_on_commit_callbacks):
    from apps.space_controls import services_access as controls
    space, manager, root = world
    _, foreign = space_with_manager("d15-control-foreign")
    space.enabled_modules = [key for key in space.enabled_modules if key not in {"notifications", "email"}]
    space.save(update_fields=["enabled_modules"])
    if kind in {"unsuspended", "read_only_lifted"}:
        # Preparatory transition's callback remains unexecuted in this transaction.
        if kind == "unsuspended":
            controls.suspend(root, space.pk, "private preparatory reason")
        else:
            controls.set_read_only(root, space.pk, "public preparatory reason")
    policy({"templates": {"space_control_" + kind: {"subject": "Control update",
        "body": "{makerspace_name}: {message}"}}})
    from apps.integrations.governance_notice_delivery import SOURCE, prepare as prepare_governance
    with django_capture_on_commit_callbacks(execute=True):
        if kind == "suspended":
            controls.suspend(root, space.pk, "private suspension explanation")
        elif kind == "unsuspended":
            controls.unsuspend(root, space.pk)
        elif kind == "read_only":
            controls.set_read_only(root, space.pk, "public read-only explanation")
        else:
            controls.lift_read_only(root, space.pk)
    logs = EmailLog.objects.filter(source_kind=SOURCE, event="space_control_" + kind)
    assert list(logs.values_list("recipient_id", "makerspace_id", "connection_kind")) == [(manager.pk, None, "platform")]
    log = logs.get()
    assert prepare_governance(log) is True
    assert log._rendered_email.subject == "Control update"
    assert log._rendered_email.text_body.startswith(space.name + ": ")
    assert "private suspension explanation" not in log._rendered_email.text_body
    assert logs.filter(recipient=foreign).count() == 0
    assert AuditLog.objects.filter(action="space_control." + {
        "read_only": "read_only_enabled"}.get(kind, kind), makerspace=space).count() == 1


@pytest.mark.parametrize("value", [
    {"space_summaries": {"01": [1]}}, {"space_summaries": {"1": [True]}},
    {"space_summaries": {"1": [1, 1]}}, {"space_summaries": {"1": "1"}},
    {"templates": {"space_control_suspended": {"subject": "{message.__class__}"}}},
    {"templates": {"hosting_request_verify": {"body": "Replace the authentication proof"}}},
    {"templates": {"space_control_suspended": {"subject": "{message!r}"}}},
])
def test_governance_editor_rejects_proof_edits_hostile_placeholders_and_bad_recipient_lists(value):
    from apps.admin_api.views_platform import PlatformEmailSettingsSerializer
    serializer = PlatformEmailSettingsSerializer(data={"operational_notices": value}, partial=True)
    assert serializer.is_valid() is False
    assert serializer.errors["operational_notices"][0].code == "invalid"
