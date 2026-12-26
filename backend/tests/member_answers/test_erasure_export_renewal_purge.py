"""Erasure, export, account purge, module purge and the renewal gate for the durable member answers."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.db import transaction

from apps.accounts.account_purge_scrub import scrub_tenant
from apps.audit.models import AuditLog
from apps.data_export.datasets import DATASET_SPECS
from apps.data_export.subject_selectors import SUBJECT_PATHS, subject_query
from apps.makerspaces import membership_renewal_conditions as conditions
from apps.makerspaces.capability_purge_plans import BY_KEY
from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.membership_erasure import anonymise
from apps.makerspaces.membership_plan_services import create_term, run_membership_renewals
from apps.makerspaces.models import MembershipPlan, MembershipTerm
from apps.member_answers import completeness, purge, services
from apps.member_answers.models import MemberAnswer, MemberDetailsReminder
from tests.member_answers.helpers import add_member, drop_feature, make_world

pytestmark = [pytest.mark.django_db(transaction=True)]
END = datetime(2026, 11, 20, 12, tzinfo=UTC)


@pytest.fixture
def world():
    space, manager, user, membership = make_world("me-world")
    services.save_details(user, membership, {"why": "private words"})
    other_user, other = add_member(space, "me-other")
    services.save_details(other_user, other, {"why": "someone else"})
    return space, manager, user, membership, other_user, other


def test_the_per_space_erasure_removes_the_answers_and_audits_the_removed_keys(world):
    space, _, _, membership, _, other = world
    MemberDetailsReminder.objects.create(makerspace=space, membership=membership, sent_count=1)
    anonymise(membership)
    assert not MemberAnswer.objects.filter(membership=membership).exists()
    assert not MemberDetailsReminder.objects.filter(membership=membership).exists()
    assert MemberAnswer.objects.filter(membership=other).count() == 1  # nobody else's answers are touched
    entry = AuditLog.objects.filter(action="membership.answers_changed", meta__via="erasure").get()
    assert entry.meta["changed_keys"] == ["why"] and "private words" not in str(entry.meta)


def test_the_account_purge_scrub_removes_only_that_persons_answers_in_that_space(world):
    space, _, user, membership, _, other = world
    with transaction.atomic():  # every caller scrubs inside one transaction
        scrub_tenant(user, space.pk, username="deleted-user")
    assert not MemberAnswer.objects.filter(membership=membership).exists()
    assert MemberAnswer.objects.filter(membership=other).count() == 1
    assert AuditLog.objects.filter(action="membership.answers_changed", meta__via="account_purge").exists()


def test_the_subject_export_reaches_a_persons_own_answers_and_nobody_elses(world):
    space, _, user, membership, other_user, other = world
    assert SUBJECT_PATHS["member_answers.MemberAnswer"] == ("membership__user",)
    assert "member_answers.MemberAnswer" in DATASET_SPECS and "member_answers.MemberDetailsReminder" in DATASET_SPECS
    own = subject_query(MemberAnswer, user, space.pk)
    assert set(own.values_list("membership_id", flat=True)) == {membership.pk}
    assert set(subject_query(MemberAnswer, other_user, space.pk).values_list("membership_id", flat=True)) == {other.pk}
    elsewhere = make_world("me-elsewhere")[0]
    assert not subject_query(MemberAnswer, user, elsewhere.pk).exists()  # a space the person is not in


def test_the_capability_purge_plan_previews_then_deletes_only_this_spaces_rows(world):
    space, _, _, membership, _, other = world
    _, _, _, foreign = make_world("me-foreign")
    services.save_details(foreign.user, foreign, {"why": "elsewhere"})
    MemberDetailsReminder.objects.create(makerspace=space, membership=membership)
    assert purge.preview(space) == {"member_answers": 2, "member_details_reminders": 1}
    plan = BY_KEY["membership.member_answers"]
    assert plan is not None
    count, labels = purge.module_delete(space)
    assert count == 3 and {"member_answers.MemberAnswer", "member_answers.MemberDetailsReminder"} <= set(labels)
    assert MemberAnswer.objects.count() == 1 and MemberAnswer.objects.get().membership_id == foreign.pk


def test_the_two_switches_are_registered_with_the_gate_needing_the_answers_switch():
    assert FEATURES["membership.member_answers"].default_enabled is False
    gate = FEATURES["membership.details_gate_access"]
    assert gate.default_enabled is False and "membership.member_answers" in gate.requires_features


def renewing(slug):
    space, manager, user, membership = make_world(slug)
    plan = MembershipPlan.objects.create(
        makerspace=space, name="Thirty", interval="custom_days", custom_days=30, amount=Decimal("0"),
        currency="usd", auto_renew=True, renewal_open_days=14)
    term = create_term(manager, membership, plan, starts_at=END - timedelta(days=30))
    return space, user, membership, term


def test_a_renewal_waits_until_the_members_details_are_complete_then_opens():
    space, user, membership, term = renewing("me-renew")
    now = term.ends_at - timedelta(days=1)
    assert conditions.hold_reason(term) == conditions.HELD_DETAILS
    assert run_membership_renewals(now=now)["opened"] == 0
    term.refresh_from_db()
    assert term.renewal_held_at is not None and not MembershipTerm.objects.filter(renewed_from=term).exists()
    assert AuditLog.objects.filter(action="membership.renewal_held", meta__reason="details").count() == 1
    status = conditions.renewal_status(membership)
    assert status["waiting_for"] == "you" and status["details_incomplete"] is True
    services.save_details(user, membership, {"why": "now complete"})
    assert conditions.hold_reason(term) is None
    assert run_membership_renewals(now=now)["opened"] == 1


def test_the_renewal_gate_is_inert_while_the_switch_is_off():
    space, _, membership, term = renewing("me-renew-off")
    drop_feature(space, "membership.member_answers", "membership.details_gate_access")
    term = MembershipTerm.objects.get(pk=term.pk)  # a fresh read: the old instance caches the space's switches
    assert conditions.hold_reason(term) is None
    assert completeness.is_complete(term.membership) is True
