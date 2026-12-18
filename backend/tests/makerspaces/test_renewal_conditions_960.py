"""FEAT-RENEWAL: renewal conditions (hold/approve, re-ask, renew-into, extra grace) and the answer-change audit."""
import json
from datetime import datetime, timedelta, UTC
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces import membership_answer_audit as answer_audit
from apps.makerspaces import membership_renewal_conditions as conditions
from apps.makerspaces.membership_admission_settings import update_settings
from apps.makerspaces.membership_plan_services import create_term, run_membership_renewals
from apps.makerspaces.membership_renewals import grace_end
from apps.makerspaces.membership_services import request_membership
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest, MembershipTerm
from apps.payments.reconciliation import mark_offline
from tests.makerspaces.test_membership_admission_api import QUESTION, person, setup_space
from tests.makerspaces.test_membership_plans import member
from tests.return_helpers import make_member, make_space, settlement_details

pytestmark = pytest.mark.django_db(transaction=True)
END = datetime(2026, 11, 20, 12, tzinfo=UTC)


def renewing(slug, **plan_fields):
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership", "member_accounts"})
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.auto_renew", "charges.enabled", "charges.membership"})
    space.save()
    manager = make_member(f"{slug}-manager", space)
    membership = member(f"{slug}-person", space)
    plan = MembershipPlan.objects.create(
        makerspace=space, name="Thirty", interval="custom_days", custom_days=30, amount=Decimal("10.00"),
        currency="usd", auto_renew=True, renewal_open_days=14, **plan_fields)
    term = create_term(manager, membership, plan, starts_at=END - timedelta(days=30))
    return space, manager, membership, plan, term


def settle(term, manager):
    run_membership_renewals(now=term.ends_at - timedelta(days=7))
    term.refresh_from_db()
    mark_offline(term.renewal_payment, manager, settlement_details())


def test_renewal_waits_for_staff_approval_then_opens():
    _, manager, _, _, term = renewing("hold-approve", renewal_requires_approval=True)
    settle(term, manager)
    now = term.ends_at - timedelta(days=7)
    assert run_membership_renewals(now=now)["opened"] == 0
    term.refresh_from_db()
    assert term.renewal_held_at is not None and not MembershipTerm.objects.filter(renewed_from=term).exists()
    run_membership_renewals(now=now)
    assert AuditLog.objects.filter(action="membership.renewal_held").count() == 1  # stamped once
    conditions.approve_renewal(manager, term)
    assert AuditLog.objects.filter(action="membership.renewal_approved", actor=manager).count() == 1
    assert run_membership_renewals(now=now)["opened"] == 1


def test_approve_refused_for_a_plan_that_does_not_ask():
    _, manager, _, _, term = renewing("approve-na")
    with pytest.raises(Exception):
        conditions.approve_renewal(manager, term)


def test_extra_grace_days_extend_the_boundary():
    _, _, _, plan, term = renewing("extra-grace", renewal_grace_days=2, renewal_extra_grace_days=5)
    assert plan.effective_grace_days == 7
    assert grace_end(term) - term.ends_at >= timedelta(days=7) - timedelta(hours=1)


def test_renew_into_by_years_opens_the_next_term_under_the_target_plan():
    space, manager, membership, plan, term = renewing("into-years")
    target = MembershipPlan.objects.create(makerspace=space, name="Senior", interval="custom_days", custom_days=30,
                                           amount=Decimal("4.00"), currency="usd")
    MembershipPlan.objects.filter(pk=plan.pk).update(renew_into={"target_plan_id": target.pk, "after_years": 1})
    plan.refresh_from_db()
    term.refresh_from_db()
    assert conditions.target_plan(term, END).pk == plan.pk  # one month in: the condition does not hold yet
    older = END + timedelta(days=800)
    assert conditions.target_plan(term, older).pk == target.pk
    # The charge and the successor both follow the plan resolved at renewal time.
    MembershipTerm.objects.filter(pk=term.pk).update(starts_at=END - timedelta(days=800), ends_at=END)
    settle(term, manager)
    assert run_membership_renewals(now=term.ends_at - timedelta(days=7))["opened"] == 1
    successor = MembershipTerm.objects.get(renewed_from=term)
    assert successor.plan_id == target.pk and successor.price == Decimal("4.00")  # charged and frozen at the target plan's renewal price
    assert AuditLog.objects.filter(action="membership.renewed_into_plan").count() == 1


def test_renew_into_by_age_needs_a_known_date_of_birth():
    space, _, _, plan, term = renewing("into-age")
    target = MembershipPlan.objects.create(makerspace=space, name="Adult", interval="monthly", currency="usd")
    MembershipPlan.objects.filter(pk=plan.pk).update(renew_into={"target_plan_id": target.pk, "age_at_least": 18})
    term = MembershipTerm.objects.select_related("plan", "membership__makerspace").get(pk=term.pk)
    assert conditions.target_plan(term, END).pk == plan.pk  # no date of birth on file: the condition does not hold


def test_group_eligibility_seam_exists_and_defaults_to_eligible():
    _, _, membership, plan, _ = renewing("seam")
    assert conditions.renewal_group_eligible(membership, plan) is True


def admitted(slug, **plan_fields):
    space, manager = setup_space(slug)
    plan = MembershipPlan.objects.create(makerspace=space, name="Open", interval="monthly", amount=0, **plan_fields)
    update_settings(manager, space, {"join_mode": "open", "application_schema": QUESTION, "default_plan": plan})
    applicant = person(f"{slug}-applicant")
    result = request_membership(applicant, space, {"why": "Build a robot"})
    return space, manager, applicant, plan, MakerspaceMembership.objects.get(pk=result["membership_id"]), result


def test_application_and_resubmission_audit_changed_keys_never_values():
    space, manager, applicant, _, _, result = admitted("answers-audit")
    entry = AuditLog.objects.get(action="membership.answers_changed")
    assert entry.meta["changed_keys"] == ["why"] and entry.meta["member_id"] == applicant.pk and entry.meta["via"] == "application"
    assert "Build a robot" not in json.dumps(entry.meta)


def test_answer_audit_ignores_unchanged_writes_and_photo_bookkeeping():
    old = json.dumps({"answers": [{"id": "why", "value": "A"}], "join_fields": {"photo": {"object_key": "k"}}})
    same = json.dumps({"answers": [{"id": "why", "value": "A"}], "join_fields": {"photo": {"object_key": "k", "applied": True}}})
    changed = json.dumps({"answers": [{"id": "why", "value": "B"}], "join_fields": {"phone": "+911"}})
    assert answer_audit.changed_keys(old, same) == []
    assert answer_audit.changed_keys(old, changed) == ["join_fields.phone", "join_fields.photo", "why"]
    assert answer_audit.changed_keys(old, None) == ["join_fields.photo", "why"]


def test_member_reconfirmation_rewrites_answers_through_the_audited_path():
    space, _, applicant, plan, membership, _ = admitted("reask", renewal_reask_answers=True, auto_renew=True)
    create_term(None, membership, plan, starts_at=END - timedelta(days=10))
    status = conditions.renewal_status(membership)
    assert status["waiting_for"] == "you" and status["asks_answers"] is True and status["application_schema"]
    with pytest.raises(Exception):
        conditions.confirm_renewal(applicant, membership)  # answers are required
    conditions.confirm_renewal(applicant, membership, answers={"why": "New project"})
    row = MembershipRequest.objects.filter(user=applicant, state="active").latest("pk")
    assert json.loads(row.application_answers)["answers"][0]["value"] == "New project"
    entry = AuditLog.objects.filter(action="membership.answers_changed", meta__via="renewal").get()
    assert entry.meta["changed_keys"] == ["why"] and "New project" not in json.dumps(entry.meta)
    assert conditions.hold_reason(conditions.current_term(membership)) is None
    with pytest.raises(Exception):
        conditions.confirm_renewal(applicant, membership, answers={"why": "again"})  # once per renewal
