"""Security purpose survives revoked standing; optional grants use operational consent."""
import pytest
from rest_framework.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts import staff_account_lifecycle, staff_account_services
from apps.accounts.authority_notices import prepare, SOURCE
from apps.accounts.models import User
from apps.integrations.delivery_content import content
from apps.integrations.models import EmailLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_resolution import resolve
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_staff, make_membership

pytestmark = pytest.mark.django_db


def test_grant_change_revoke_confirmations_without_membership_module(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *args: None)
    space = Makerspace.objects.create(name="Authority", slug="authority", enabled_modules=["staff_admin", "email"])
    manager = make_staff(space, username="notice-manager")
    user = User.objects.create_user("notice-person", email="owner@example.test", email_verified_at=timezone.now())
    make_membership(user, space)
    row = staff_account_services.grant(manager, space.pk, user_id=user.pk, roles=["inventory_manager"])
    grant = NotificationEnvelope.objects.get(source_kind="accounts.staff_role", recipient=user)
    assert (grant.feature, grant.stream, grant.event) == ("api_access", "accounts", "staff_role_granted")
    assert [target.channel for target in resolve(grant)] == ["email"]
    from apps.notifications.models_preferences import NotificationPreference as PersonalPreference
    PersonalPreference.objects.create(makerspace=space, user=user, category="api_access", channels=[], email_fallback=False)
    assert resolve(grant) == []
    staff_account_lifecycle.revoke(manager, space.pk, row.pk, reason="Removed authority")
    log = EmailLog.objects.get(source_kind=SOURCE, recipient=user)
    assert log.event == "staff_role_revoked"
    assert log.makerspace_id is None
    assert prepare(log) is True
    assert content(log).to_email == user.email
    assert list(NotificationEnvelope.objects.filter(source_kind="accounts.authority_summary").values_list(
        "recipient_id", flat=True)) == [manager.pk]
    assert resolve(grant) == []
    before = EmailLog.objects.filter(source_kind=SOURCE).count()
    with pytest.raises(ValidationError) as refused:
        staff_account_lifecycle.revoke(manager, space.pk, row.pk)
    assert refused.value.status_code == 400
    assert refused.value.get_codes() == {"detail": "invalid"}
    assert EmailLog.objects.filter(source_kind=SOURCE).count() == before


def test_access_status_confirmation_once_and_rollback(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *args: None)
    user = User.objects.create_user("restricted-notice", email="restricted@example.test", email_verified_at=timezone.now())
    with transaction.atomic():
        user.access_status = "restricted"
        user.save(update_fields=["access_status"])
        user.save(update_fields=["access_status"])
    log = EmailLog.objects.get(source_kind=SOURCE, recipient=user)
    assert log.event == "access_restricted"
    assert prepare(log) is True
    with pytest.raises(RuntimeError), transaction.atomic():
        user.access_status = "active"
        user.save(update_fields=["access_status"])
        raise RuntimeError("rollback")
    assert EmailLog.objects.filter(source_kind=SOURCE, recipient=user).count() == 1
