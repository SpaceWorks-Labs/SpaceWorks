"""Promoted or readmitted: the refund the first decision opened ends with it (PostgreSQL)."""
from decimal import Decimal

import pytest

from apps.events.hackathons.team_payments import _team_balance_is_settled, close_team_charge
from apps.events.judging import options
from apps.events.programme_charges import close_charge
from apps.events.submissions.promotion_fees import reopen_entry_fees
from apps.payments.models import RefundCase
from apps.payments.services_refund_cases import request_refund
from tests.hackmoney_local.helpers import command, enable, paid_fee, projects, team_charge, world  # noqa: F401

pytestmark = pytest.mark.django_db


def _fees_on(world):  # noqa: F811
    enable(world, "events.entry_fees", "events.paid_teams")
    options.update(world.event.pk, actor=world.manager, data=command(0, entry_fee="500.00", team_fee="1500.00"))


def _drop(world, project):  # noqa: F811
    return close_charge(event=world.event, subject_type="submission_fee", subject_id=project.pk, actor=world.manager,
                        reason_code="not_shortlisted", audit_action="event.submission.fee_closed")


def test_a_promoted_project_keeps_no_refund_that_joined_the_leaders_request(world):  # noqa: F811
    _fees_on(world)
    project = projects(world)[0]
    payment = paid_fee(world, project)
    payment.refresh_from_db()
    request_refund(payment, member=project.team.leader, reason="Please")
    case = _drop(world, project)
    assert (case.kind, case.due_amount) == ("due", Decimal("500.00")) and _drop(world, project) is None

    assert reopen_entry_fees(event=world.event, projects=[project], actor=world.manager) == []
    assert [row.status for row in RefundCase.objects.filter(payment=payment)] == ["void"]

    again = _drop(world, project)  # out a second time: owed once more, and once only
    assert again.pk != case.pk and again.due_amount == Decimal("500.00") and _drop(world, project) is None
    reopen_entry_fees(event=world.event, projects=[project], actor=world.manager)
    assert set(RefundCase.objects.filter(payment=payment).values_list("status", flat=True)) == {"void"}


def test_a_readmitted_team_keeps_no_refund_that_joined_the_leaders_request(world):  # noqa: F811
    _fees_on(world)
    team = projects(world)[0].team
    payment = team_charge(world, team)
    payment.refresh_from_db()
    request_refund(payment, member=team.leader, reason="Please")
    close_team_charge(team, world.manager)
    assert not _team_balance_is_settled(payment)

    assert team_charge(world, team, status="pending").pk == payment.pk  # the same charge, still paid
    assert RefundCase.objects.get(payment=payment).status == "void" and _team_balance_is_settled(payment)
