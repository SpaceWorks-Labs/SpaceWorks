"""Travel-support policy, reminder, receipt and API regressions."""

import ast
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.event_reimbursements import award_workflow, programme_workflow, receipt_commands, reminders
from apps.event_reimbursements.models import GrantAward
from apps.event_reimbursements.payout_facts import facts_for
from apps.event_reimbursements.projections import claim_detail, request_detail
from apps.event_reimbursements.serializers_finance import ClaimReviewCommand
from apps.operations.models_reminders import ReminderSchedule
from apps.payments.event_payouts.attachment_models import FinanceAttachment
from .conftest import cmd
from .helpers import requested, submitted


@pytest.mark.parametrize("mode", [[], {}])
def test_claim_review_refuses_non_text_mode(mode):
    with pytest.raises(ValidationError) as caught:
        ClaimReviewCommand(data={"mode": mode}).is_valid(raise_exception=True)
    assert (caught.value.status_code, caught.value.detail["code"]) == (400, "review_mode_required")


@pytest.mark.parametrize(("accepted_required", "live_required"), [(True, False), (False, True)])
def test_payout_project_eligibility_follows_the_accepted_award(monkeypatch, accepted_required, live_required):
    from apps.event_reimbursements import payout_preflight

    claim = SimpleNamespace(award=SimpleNamespace(
        calculation_snapshot={"require_project_submission": accepted_required}), member=SimpleNamespace(is_active=True))
    programme = SimpleNamespace(require_project_submission=live_required)
    monkeypatch.setattr(payout_preflight, "current_evidence", lambda **kwargs: {
        "registration_id": 1, "attendance_revision": 1, "checkin_ids": [], "invalidated_through_checkin_id": 0,
        "attestation_uuid": None, "attendance_required": False, "eligible": not accepted_required,
        "participation_valid": True, "event_cancelled": False,
    })
    facts = facts_for(claim=claim, programme=programme, obligation=SimpleNamespace(eligibility_revision=1))
    assert (facts.attendance_eligible, facts.project_eligible, facts.eligible) == (
        True, not accepted_required, not accepted_required,
    )


def test_receipt_command_locks_bound_claim_before_attachment(monkeypatch):
    binding = uuid4()
    ctx = SimpleNamespace(event=SimpleNamespace(pk=1, makerspace_id=2), actor=object())
    assets = Mock()
    assets.values_list.return_value.first.return_value = binding
    asset = assets.select_for_update.return_value.filter.return_value.first.return_value
    trace = Mock()
    trace.attach_mock(assets.select_for_update, "asset_lock")
    monkeypatch.setattr(FinanceAttachment.objects, "filter", lambda **kwargs: assets)
    monkeypatch.setattr(receipt_commands, "_locked_claim", trace.claim_lock)

    assert receipt_commands._locked_asset(ctx, 3) is asset
    assert trace.mock_calls[0].args == (ctx, binding)
    assert trace.mock_calls[0][0] == "claim_lock"
    assert trace.mock_calls[1][0] == "asset_lock"
    assets.select_for_update.return_value.filter.assert_called_once_with(binding_uuid=binding)


@pytest.mark.django_db(transaction=True)
def test_programme_saves_project_policy_and_legacy_mirror_together(make_world):
    w = make_world(hackathon=True, policy={"require_project_submission": True})
    assert (w.programme.required_submission, w.programme.require_project_submission) == ("any_stage", True)
    for required, mirror in (("none", False), ("final_stage", True)):
        result = programme_workflow.configure(request=w.finance, event_id=w.event.pk, data=cmd(
            w.programme.version, policy_revision=w.programme.finance_policy_revision, pool_id=w.pool.pk,
            expected_pool_version=w.pool.version, settings={"required_submission": required},
            budget_delta_minor=0, reason_code="approved",
        ))
        w.programme.refresh_from_db()
        w.pool.refresh_from_db()
        assert result["version"] == w.programme.version
        assert (w.programme.required_submission, w.programme.require_project_submission) == (required, mirror)


@pytest.mark.django_db(transaction=True)
def test_disabled_staff_claims_refuses_before_looking_up_beneficiary(world):
    world.space.enabled_features = [key for key in world.space.enabled_features if key != "events.staff_claims"]
    world.space.save(update_fields=["enabled_features"])
    client = APIClient()
    client.force_authenticate(world.manager, token=world.finance.auth)
    data = cmd(category="rail", amount_minor=10000, currency="INR")
    response = client.post(reverse("admin-event-reimbursement-staff-claim", kwargs={"pk": world.event.pk}),
                           data, format="json", HTTP_ORIGIN="http://localhost:5000",
                           HTTP_IDEMPOTENCY_KEY=str(data["operation_id"]))
    assert (response.status_code, response.data["code"], response.data["feature"]) == (
        404, "feature_disabled", "events.staff_claims",
    )


@pytest.mark.django_db(transaction=True)
def test_an_ordinary_award_with_booking_reason_can_submit_a_claim(world, monkeypatch):
    grant = requested(world)
    result = award_workflow.decide(request=world.finance, event_id=world.event.pk, request_id=grant.pk, data=cmd(
        grant.version, expected_award_version=None, expected_pool_version=world.pool.version,
        outcome="award", amount_minor=10000, currency="INR", reason_code="direct_booking",
    ))
    award = GrantAward.objects.get(pk=result["award_id"])
    award_workflow.respond(event_id=world.event.pk, actor=world.owner, request=world.member_session,
                           data=cmd(award.version, award_revision=award.revisions.get().revision), accept=True)
    award.refresh_from_db()
    claim, _, _ = submitted(world, monkeypatch, award=award)
    assert (award.calculation_snapshot["mode"], claim.state) == ("need_based", "submitted")
    with CaptureQueriesContext(connection) as queries:
        assert request_detail(award.request, screening=True)["award"]["id"] == award.pk
    assert sum('FROM "event_reimbursements_grantaward"' in query["sql"] for query in queries) == 1
    with CaptureQueriesContext(connection) as queries:
        detail = claim_detail(claim, finance=True)
    assert detail["revisions"][0]["lines"][0]["receipt"]["state"] == "attached"
    review_line, = detail["review_lines"]
    assert (review_line["duplicate_receipt"], review_line["receipt_use_version"]) == (False, 1)
    assert not any('FROM "payments_financeattachment"' in query["sql"] for query in queries)
    receipt_queries = [query["sql"] for query in queries if 'FROM "payments_receiptuse"' in query["sql"]]
    assert len(receipt_queries) == 1
    assert 'AS "duplicate_receipt"' in receipt_queries[0]


@pytest.mark.django_db(transaction=True)
def test_reminder_discovery_ignores_offsets_before_the_offer_existed(world, monkeypatch):
    grant = requested(world)
    result = award_workflow.decide(request=world.finance, event_id=world.event.pk, request_id=grant.pk, data=cmd(
        grant.version, expected_award_version=None, expected_pool_version=world.pool.version,
        outcome="award", amount_minor=10000, currency="INR", reason_code="need_based",
    ))
    award = GrantAward.objects.get(pk=result["award_id"])
    invalid = -int((award.accept_by - award.offered_at).total_seconds()) - 1
    valid = -3600
    monkeypatch.setattr(reminders, "reminder_offsets", lambda *args: (invalid, valid))
    now = timezone.now()
    zone = timezone.get_current_timezone()
    subject, = reminders.discover_awards(world.space, now, 1, zone)
    assert subject.offsets == (valid,)
    ReminderSchedule.objects.create(makerspace=world.space, source="event_reimbursements.award_accept",
        subject=subject.subject, kind=subject.kind, offset_seconds=valid, due_at=subject.due_at,
        remind_at=subject.due_at + timedelta(seconds=valid))
    assert list(reminders.discover_awards(world.space, now, 1, zone)) == []


@pytest.mark.parametrize(("module", "count"), [("views_admin", 16), ("views_member", 10), ("views_receipts", 4)])
def test_every_reimbursement_operation_has_a_summary(module, count):
    path = Path(__file__).resolve().parents[2] / "apps" / "event_reimbursements" / f"{module}.py"
    operations = [method for cls in ast.parse(path.read_text(encoding="utf-8")).body if isinstance(cls, ast.ClassDef)
                  for method in cls.body if isinstance(method, ast.FunctionDef)
                  and method.name in {"get", "post", "put", "patch", "delete"}]
    assert len(operations) == count
    for method in operations:
        decoration, = [
            decorator for decorator in method.decorator_list if isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Name) and decorator.func.id == "extend_schema"
        ]
        summary, = [ast.literal_eval(keyword.value) for keyword in decoration.keywords if keyword.arg == "summary"]
        assert isinstance(summary, str) and summary.strip()


@pytest.mark.django_db(transaction=True)
def test_screening_cannot_address_an_open_claim_for_review(world):
    from apps.accounts.models import User
    from apps.event_reimbursements.models import ReimbursementClaim
    from tests.accounts.test_reauthentication import request as session_request
    from tests.events.manual_grant_fixture import create_manual_grant
    from .helpers import accepted

    claim = ReimbursementClaim.objects.create(award=accepted(world), event=world.event, member=world.owner,
        effective_due_at=world.programme.claim_due_at, state="open")
    reviewer = User.objects.create_user(username="travel-screening-only", account_kind="member")
    create_manual_grant(makerspace=world.space, event=world.event, user=reviewer,
                        permissions=["review_reimbursements"], granted_by=world.manager)
    session = session_request(reviewer, surface="member")
    client = APIClient()
    client.force_authenticate(reviewer, token=session.auth)
    path = reverse("admin-event-reimbursement-claim-review", kwargs={"pk": world.event.pk, "claim_id": claim.pk})
    data = cmd(claim.version, mode="recommend", claim_revision_id=1, recommendation="approve", reason_code="approved")
    response = client.post(path, data, format="json", HTTP_ORIGIN="http://localhost:5000",
                           HTTP_IDEMPOTENCY_KEY=str(data["operation_id"]))
    assert (response.status_code, response.data["code"]) == (404, "not_found")


@pytest.mark.django_db(transaction=True)
def test_decision_evidence_reads_receipt_use_and_allocation_as_sets(world, monkeypatch):
    from apps.event_reimbursements.decision_summary import _receipt_evidence

    claim, asset, line_id = submitted(world, monkeypatch)
    claim.event = world.event
    line = claim.current_revision.lines.get(line_uuid=line_id)
    with CaptureQueriesContext(connection) as queries:
        uses, allocations = _receipt_evidence(claim, [SimpleNamespace(line=line)])
    use = uses[asset.sha256]
    allocation = allocations[(use.pk, line_id, line.original_amount_minor)]
    assert (allocation.use_version, allocation.claim_uuid, allocation.amount_minor) == (
        use.version, claim.uuid, line.original_amount_minor,
    )
    assert len(queries) == 2
