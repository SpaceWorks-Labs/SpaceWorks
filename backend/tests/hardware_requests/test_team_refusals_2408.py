"""Decision 2408 in hackathons: an RSVP, a confirmation and a team's submission or mentoring visit never tell staff,
a team-mate or a mentor why somebody else may not take part. Database-free.
"""
from types import SimpleNamespace

import pytest

from apps.events import registration_access
from apps.events.hackathons import admission_rsvp, admission_transactions, admission_workflow
from apps.events.hackathons.admission_errors import ProgrammeError
from apps.hardware_requests import lending_privacy as privacy
from apps.presence.guard import MembershipPaused

MANAGER, STAFF = SimpleNamespace(pk=1), SimpleNamespace(pk=2)
MEMBER, MATE = SimpleNamespace(pk=3, access_status="active"), SimpleNamespace(pk=4, access_status="active")
EVENT = SimpleNamespace(pk=7, makerspace_id=1, makerspace=object())


@pytest.fixture(autouse=True)
def rules(monkeypatch):
    def access(_event, member, **_):
        if member is MEMBER:
            raise MembershipPaused()
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: getattr(viewer, "pk", None) == MANAGER.pk)
    monkeypatch.setattr(registration_access, "require_registration_access", access)


class Rows(list):
    def filter(self, **_):
        return self

    def select_related(self, *_):
        return self


def _rsvp_gate(monkeypatch, actor, application_id):
    """The admission gate `rsvp` hands to its command, run without the command."""
    held = {}

    def command(**kwargs):
        held.update(kwargs)
        raise InterruptedError
    subjects = Rows(SimpleNamespace(member=person, cohort_id=9, pk=person.pk) for person in (MATE, MEMBER))
    monkeypatch.setattr(admission_rsvp, "command", command)
    monkeypatch.setattr(admission_rsvp, "HackathonApplication", SimpleNamespace(objects=subjects))
    monkeypatch.setattr(admission_rsvp, "get_object_or_404", lambda rows, **_: rows[0])
    with pytest.raises(InterruptedError):
        admission_rsvp.rsvp(event_id=7, actor=actor, data={"decision": "accept"}, application_id=application_id)
    held["gate"](EVENT)


@pytest.mark.parametrize("actor, application_id", [(STAFF, 3), (MATE, None)])
def test_an_rsvp_for_somebody_else_is_neutral(monkeypatch, actor, application_id):
    with pytest.raises(privacy.LendingRulesNotMet) as told:
        _rsvp_gate(monkeypatch, actor, application_id)
    assert told.value.detail == {"code": "lending_rules", "detail": privacy.neutral_person_sentence()}


@pytest.mark.parametrize("actor, application_id", [(MANAGER, 3), (MEMBER, None)])
def test_an_rsvp_names_the_rule_to_the_person_and_to_a_member_manager(monkeypatch, actor, application_id):
    with pytest.raises(MembershipPaused):
        _rsvp_gate(monkeypatch, actor, application_id)


def test_confirming_an_applicant_is_neutral_for_staff(monkeypatch):
    monkeypatch.setattr(admission_transactions, "require_member", lambda _: None)
    with pytest.raises(privacy.LendingRulesNotMet):
        registration_access.require_confirmable(EVENT, MEMBER, actor=STAFF)
    for reader in (MANAGER, MEMBER):
        with pytest.raises(MembershipPaused):
            registration_access.require_confirmable(EVENT, MEMBER, actor=reader)


def test_a_restricted_applicant_is_neutral_for_staff_too():
    restricted = SimpleNamespace(pk=6, is_active=True, access_status="restricted", account_kind="member",
                                 is_authenticated=True, retired_at=None, merged_into_id=None,
                                 is_tenant_dump_stub=False, deletion_requested_at=None, must_change_password=False)
    with pytest.raises(privacy.LendingRulesNotMet):
        registration_access.require_confirmable(EVENT, restricted, actor=STAFF)
    for reader in (MANAGER, restricted):
        with pytest.raises(ProgrammeError) as exact:
            registration_access.require_confirmable(EVENT, restricted, actor=reader)
        assert "account_inactive" in str(exact.value.detail)


def test_a_mask_leaves_every_other_programme_refusal_alone():
    with pytest.raises(ProgrammeError) as told, privacy.private_refusals(STAFF, 1, MEMBER.pk):
        raise ProgrammeError("stale_version", "Refresh.")
    assert "stale_version" in str(told.value.detail)


def _team(monkeypatch, actor):
    members = Rows(SimpleNamespace(member=person, member_id=person.pk, application=SimpleNamespace(
        event_id=7, member_id=person.pk, state="confirmed", registration_id=1,
        registration=SimpleNamespace(status="registered"))) for person in (MATE, MEMBER))
    team = SimpleNamespace(event=EVENT, memberships=members, eligibility_exceptions=Rows(), state="active",
                           eligibility_issue="")
    monkeypatch.setattr(admission_workflow, "get_object_or_404", lambda *_, **__: team)
    monkeypatch.setattr(admission_transactions, "require_programme", lambda _: SimpleNamespace(
        team_min=1, team_max=4, attendance_required=False, team_mode="open"))
    monkeypatch.setattr("apps.events.hackathons.admission_cohorts.roster_hash", lambda _: "")
    admission_workflow.require_team_eligible(team_id=1, event_id=7, at=None, actor=actor)


@pytest.mark.parametrize("actor", [STAFF, MATE, None], ids=["mentor", "team-mate", "nobody named"])
def test_a_team_refusal_names_neither_the_reason_nor_the_member(monkeypatch, actor):
    with pytest.raises(privacy.LendingRulesNotMet) as told:
        _team(monkeypatch, actor)
    assert told.value.detail == {"code": "lending_rules", "detail": privacy.neutral_team_sentence()}


@pytest.mark.parametrize("actor", [MEMBER, MANAGER], ids=["the member", "a member manager"])
def test_a_team_refusal_is_exact_for_the_member_and_for_a_member_manager(monkeypatch, actor):
    with pytest.raises(MembershipPaused):
        _team(monkeypatch, actor)
