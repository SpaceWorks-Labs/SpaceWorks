"""Governance source authority is reloaded from the committed transition receipt."""
import pytest

from apps.accounts.models import User
from apps.integrations.governance_notice_delivery import SOURCE, prepare, queue
from apps.integrations.models import EmailLog, PlatformEmailSettings
from apps.organizations.models import Organization
from apps.organizations.services_review import decide, submit_new
from apps.space_controls.services_access import suspend, unsuspend
from tests.makerspaces.l4_helpers import space_with_manager

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_platform]


@pytest.fixture
def governance(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *_: None)
    root = User.objects.create_superuser(username="d15-governance-root", role="superadmin", email="operator@example.test")
    person = User.objects.create_user(username="d15-governance-person", email="creator@example.test")
    org = Organization.objects.create(name="D15 organization", slug="d15-organization", created_by=person)
    return root, person, org


def test_organization_review_receipt_has_exact_recipients_and_cannot_replay_old_review(governance):
    root, person, org = governance
    outsider = User.objects.create_user(username="d15-outsider", email="outsider@example.test")
    submit_new(org, person)
    log = EmailLog.objects.get(source_kind=SOURCE)
    assert (log.recipient_id, log.event, log.makerspace_id) == (root.pk, "organization_review_submitted", None)
    assert prepare(log) is True
    queue(org, "organization_review_submitted")
    assert EmailLog.objects.filter(source_kind=SOURCE).count() == 1
    decide(org, root, "approve")
    decision = EmailLog.objects.get(source_kind=SOURCE, event="organization_review_approved")
    assert decision.recipient_id == person.pk
    assert prepare(log) is False
    assert prepare(decision) is True
    assert EmailLog.objects.filter(source_kind=SOURCE, recipient=outsider).count() == 0
    org.created_by = outsider
    org.save(update_fields=["created_by"])
    assert prepare(decision) is False


def test_control_retries_rebuild_private_content_and_recheck_current_authority(governance):
    root, _, _ = governance
    space, manager = space_with_manager("d15-control-retry")
    row = PlatformEmailSettings.load()
    row.operational_notices = {"templates": {"space_control_suspended": {"subject": "Platform notice", "body": "{message}"}}}
    row.save(update_fields=["operational_notices"])
    suspend(root, space.pk, "private internal suspension reason")
    log = EmailLog.objects.get(source_kind=SOURCE, event="space_control_suspended")
    assert (log.recipient_id, log.makerspace_id, log.connection_kind) == (manager.pk, None, "platform")
    assert prepare(log) is True
    assert log._rendered_email.subject == "Platform notice"
    assert "private internal suspension reason" not in log._rendered_email.text_body
    assert EmailLog.objects.values_list("text_body", flat=True).get(pk=log.pk) == ""
    manager.is_active = False
    manager.save(update_fields=["is_active"])
    assert prepare(log) is False
    manager.is_active = True
    manager.save(update_fields=["is_active"])
    unsuspend(root, space.pk)
    assert prepare(log) is False
    restored = EmailLog.objects.get(source_kind=SOURCE, event="space_control_unsuspended")
    assert prepare(restored) is True


def test_governance_suppression_wins_and_queue_failure_keeps_the_state_change(governance, monkeypatch):
    from apps.integrations.email_preferences import address_hash
    from apps.integrations.models_suppression import EmailSuppression
    root, person, org = governance
    submit_new(org, person)
    log = EmailLog.objects.get(source_kind=SOURCE)
    EmailSuppression.objects.create(makerspace=None, address_hash=address_hash(None, root.email), reason="bounce")
    assert prepare(log) is False
    def broken(*_args, **_kwargs):
        raise RuntimeError("provider queue unavailable")
    monkeypatch.setattr("apps.integrations.platform_mail_intents.queue", broken)
    decide(org, root, "approve")
    org.refresh_from_db()
    assert org.review_status == "approved"
    assert EmailLog.objects.filter(source_kind=SOURCE).count() == 1
