"""All review states x real decision vocabulary, with exact history and audit deltas."""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.organizations import services_review
from apps.organizations.models import Organization, OrganizationReview
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.organizations.test_cross_audit_governance_cx9_wp4 import setup
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations]
# This is an independent workflow specification, not an expected value read from _DECISIONS.
ALLOWED = {
    ("pending_review", "approve"): ("approved", "approved"),
    ("changes_requested", "approve"): ("approved", "approved"),
    ("pending_review", "decline"): ("declined", "declined"),
    ("changes_requested", "decline"): ("declined", "declined"),
    ("pending_review", "request_changes"): ("changes_requested", "changes_requested"),
    ("approved", "suspend"): ("suspended", "suspended"),
    ("suspended", "reactivate"): ("approved", "reactivated"),
}


def snapshot():
    return (list(Organization.objects.order_by("pk").values()),
            list(OrganizationReview.objects.order_by("pk").values()),
            list(AuditLog.objects.order_by("pk").values()))


def root():
    actor = User.objects.create_superuser(username="review-census-root", email="review@example.test",
                                         role=User.Role.SUPERADMIN, access_status="active")
    return bearer_client(actor, recent=True)


def review_audits(before, org, user, action):
    """605(a): deactivating an organization also records lost authority."""
    delta = list(AuditLog.objects.exclude(pk__in=before).order_by("pk"))
    expected = [("organization.review_" + action, str(org.pk))]
    if action == "declined":
        expected = [("account.authority_notice_queued", str(user.pk)),
                    ("rls.capability_used", ""), ("rls.capability_used", ""),
                    ("organization.authority_notice_queued", str(user.pk)), *expected]
        assert [row.meta["path"] for row in delta if row.action == "rls.capability_used"] == [
            "security-purpose-media", "global-authority-summaries"]
        assert delta[0].meta["event"] == "authority_changed"
        assert delta[-2].meta["loss"] is True
    assert [(row.action, row.target_id) for row in delta] == expected


def test_review_registry_has_no_unreviewed_transition_or_decision():
    assert dict(services_review._DECISIONS) == ALLOWED
    assert services_review.DECISIONS == {decision for _, decision in ALLOWED}
    assert {state for state, _ in ALLOWED} | {end for end, _ in ALLOWED.values()} == set(
        Organization.ReviewStatus.values)


@pytest.mark.parametrize("state", Organization.ReviewStatus.values)
@pytest.mark.parametrize("decision", sorted(services_review.DECISIONS))
def test_every_review_state_decision_pair_changes_once_or_refuses_without_writes(state, decision):
    org, governor, _ = setup()
    Organization.objects.filter(pk=org.pk).update(review_status=state, created_by=governor)
    client = root()
    url = reverse("admin-organization-review", args=[org.pk])
    before = snapshot()
    from apps.tenant_rls.capabilities import reset_sampling
    reset_sampling()
    body = {"decision": decision, "reason": "Reviewed safely — 工房"}
    expected = ALLOWED.get((state, decision))
    if expected is None:
        with no_domain_writes():
            refused = client.post(url, body, format="json")
        assert (refused.status_code, refused.data["code"]) == (409, "organization_conflict")
        assert snapshot() == before
        return
    response = client.post(url, body, format="json")
    assert (response.status_code, response.data.get("code")) == (200, None)
    org.refresh_from_db()
    assert (response.data["id"], response.data["review_status"], org.review_status) == (
        org.pk, expected[0], expected[0])
    assert org.is_active is (decision != "decline")
    assert list(OrganizationReview.objects.filter(organization=org)
                .values_list("action", "reason")) == [(expected[1], body["reason"])]
    review_audits([row["id"] for row in before[2]], org, governor, expected[1])
    after = snapshot()
    with no_domain_writes():
        replay = client.post(url, body, format="json")
    assert (replay.status_code, replay.data["code"]) == (409, "organization_conflict")
    assert snapshot() == after


@pytest.mark.parametrize("state", Organization.ReviewStatus.values)
def test_resubmit_from_every_standing_preserves_history_on_forbidden_transition(state):
    org, actor, _ = setup()
    Organization.objects.filter(pk=org.pk).update(review_status=state)
    client = bearer_client(actor, recent=True)
    url = reverse("admin-organization-resubmit", args=[org.pk])
    before = snapshot()
    if state != "changes_requested":
        with no_domain_writes():
            refused = client.post(url, {"note": "Updated"}, format="json")
        assert (refused.status_code, refused.data["code"]) == (409, "organization_conflict")
        assert snapshot() == before
    else:
        response = client.post(url, {"note": "Updated"}, format="json")
        assert (response.status_code, response.data.get("code")) == (200, None)
        org.refresh_from_db()
        assert (response.data["review_status"], org.review_status) == ("pending_review", "pending_review")
        assert list(OrganizationReview.objects.filter(organization=org)
                    .values_list("action", "reason")) == [("submitted", "Updated")]
        assert AuditLog.objects.count() == len(before[2]) + 1
        assert AuditLog.objects.filter(action="organization.review_submitted", target_id=str(org.pk)).count() == 1
        after = snapshot()
        with no_domain_writes():
            replay = client.post(url, {"note": "Updated"}, format="json")
        assert (replay.status_code, replay.data["code"]) == (409, "organization_conflict")
        assert snapshot() == after


@pytest.mark.parametrize("decision", sorted(services_review.DECISIONS))
def test_review_provider_failure_cannot_undo_the_decision(decision, monkeypatch,
                                                         django_capture_on_commit_callbacks):
    state = next(state for state, choice in ALLOWED if choice == decision)
    org, actor, _ = setup()
    actor.email = "applicant@example.test"
    actor.save(update_fields=["email"])
    Organization.objects.filter(pk=org.pk).update(review_status=state, created_by=actor)
    client, calls = root(), []
    def outage(**kwargs):
        calls.append(kwargs)
        raise OSError("Provider unavailable")
    from apps.integrations.governance_notice_delivery import prepare
    from apps.integrations.models import EmailLog
    def unavailable_delivery(log_id):
        log = EmailLog.objects.get(pk=log_id)
        if log.source_kind != "platform.governance":
            return  # This case holds the independent authority mail, too.
        assert prepare(log) is True
        outage(to_email=log._rendered_email.to_email, makerspace=None, event=log.event)
    # The outbox now owns provider handoff. Exercise its committed callback and
    # live source preparation instead of patching the retired inline sender.
    monkeypatch.setattr("apps.integrations.platform_mail_intents._enqueue", unavailable_delivery)
    before = list(AuditLog.objects.values_list("pk", flat=True))
    from apps.tenant_rls.capabilities import reset_sampling
    reset_sampling()
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(reverse("admin-organization-review", args=[org.pk]),
                               {"decision": decision, "reason": "Staff decision"}, format="json")
    assert (response.status_code, response.data.get("code")) == (200, None)
    org.refresh_from_db()
    outcome, action = ALLOWED[(state, decision)]
    assert org.review_status == outcome
    assert len(calls) == 1
    assert (calls[0]["to_email"], calls[0]["makerspace"], calls[0]["event"]) == (
        actor.email, None, "organization_review_" + action)
    review_audits(before, org, actor, action)
    assert OrganizationReview.objects.filter(organization=org, action=action).count() == 1
    assert list(EmailLog.objects.filter(source_kind="platform.governance")
        .values_list("recipient_id", "event", "status")) == [(actor.pk, "organization_review_" + action, "pending")]
