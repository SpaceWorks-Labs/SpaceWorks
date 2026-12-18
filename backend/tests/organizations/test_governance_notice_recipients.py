import pytest
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.authority_notices import SOURCE, prepare
from apps.integrations.models import EmailLog
from apps.organizations.models import OrganizationMembership
from apps.organizations.services_governance import update_membership
from tests.organizations.test_self_governance import setup_governed

pytestmark = pytest.mark.django_db


def test_governance_loss_uses_affected_account_receipt_and_noop_is_silent(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *args: None)
    org, governor, _ = setup_governed()
    user = User.objects.create_user("losing-governor", email="governor@example.test", email_verified_at=timezone.now())
    membership = OrganizationMembership.objects.create(organization=org, user=user,
        governance_actions=["manage_organization_members"])
    update_membership(org, membership.pk, actor=governor, governance_actions=[])
    log = EmailLog.objects.get(source_kind=SOURCE)
    assert (log.recipient_id, log.event, log.makerspace_id) == (user.pk, "authority_changed", None)
    assert prepare(log) is True
    update_membership(org, membership.pk, actor=governor, governance_actions=[])
    assert EmailLog.objects.filter(source_kind=SOURCE).count() == 1
