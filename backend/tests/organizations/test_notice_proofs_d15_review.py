"""D15 notice proof for `organization_review_submitted`.

The real writer is `services_review.submit_new`: it records the `organization.review_submitted` receipt and the
governance source mails every platform superadmin on the platform connection (never a tenant's mail). The row
written is the receipt-keyed `EmailLog` (source `platform.governance`, no makerspace).
"""
import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.integrations.governance_notice_delivery import SOURCE, queue
from apps.integrations.models import EmailLog
from apps.organizations.models import Organization
from apps.organizations.services_review import decide, resubmit, submit_new
from tests.makerspaces.l4_helpers import space_with_manager

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_organizations]


def test_organization_review_submitted_mails_exactly_the_platform_superadmins_once_and_a_replay_or_refusal_adds_none(
        monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *_: None)
    key = "organization_review_submitted"
    first = User.objects.create_superuser(username="d15-review-root-1", role="superadmin", email="root1@example.test")
    second = User.objects.create_superuser(username="d15-review-root-2", role="superadmin", email="root2@example.test")
    applicant = User.objects.create_user(username="d15-review-applicant", email="applicant@example.test")
    _space, space_manager = space_with_manager("d15-review-space")  # staff of a tenant are not platform operators
    org = Organization.objects.create(name="D15 review org", slug="d15-review-org", created_by=applicant)
    logs = EmailLog.objects.filter(source_kind=SOURCE, event=key)
    assert logs.count() == 0
    submit_new(org, applicant)
    assert logs.count() == 2
    assert set(logs.values_list("recipient_id", flat=True)) == {first.pk, second.pk}
    assert set(logs.values_list("makerspace_id", flat=True)) == {None}
    assert set(logs.values_list("connection_kind", flat=True)) == {"platform"}
    assert not logs.filter(recipient=applicant).exists() and not logs.filter(recipient=space_manager).exists()
    queue(org, key)  # a replay of the committed receipt dedupes on (receipt, recipient)
    assert logs.count() == 2
    with pytest.raises(PermissionDenied):  # someone with no organization governance cannot resubmit it
        resubmit(org, space_manager, "please look again")
    assert logs.count() == 2
    decide(org, first, "approve")  # the decision mails the creator, never the superadmins again
    assert logs.count() == 2
    assert EmailLog.objects.filter(source_kind=SOURCE, event="organization_review_approved").count() == 1
