"""Staff money lists name people, and never someone the viewer may not see (screens-03 F4)."""
from types import SimpleNamespace

import pytest

from apps.events.judging.people_names import with_people
from apps.events.judging.serializers_l21b import PayoutRead, PrizeShareRow, PrizeTeamMember
from apps.events.judging.serializers_money import DepositRow, MissingTeamChargeRead
from apps.events.judging.serializers_prize import OutcomeRead, StaffClaimRow
from apps.events.judging.views_signals import ShortlistSignalRead

EVENT = SimpleNamespace(makerspace_id=3)
PEOPLE = [SimpleNamespace(pk=11, display_name="Asha Rao", username="asha"),
          SimpleNamespace(pk=12, display_name="", username="binu")]


@pytest.fixture
def lookups(monkeypatch):
    """Record every user query; everyone is in scope and visible unless a test narrows it."""
    from apps.accounts.models import User
    asked = []

    def find(pk__in):
        asked.append(set(pk__in))
        return SimpleNamespace(only=lambda *_fields: [row for row in PEOPLE if row.pk in pk__in])
    monkeypatch.setattr(User, "objects", SimpleNamespace(filter=find))
    monkeypatch.setattr("apps.events.unit_scope.allowed_ids", lambda *_args: None)
    monkeypatch.setattr("apps.accounts.pii_presentation.pii_visible", lambda *_args, **_kw: True)
    return asked


def named(rows):
    return with_people(rows, actor=object(), event=EVENT, fields={"member_id": "member_name"})


def test_one_query_names_every_row(lookups):
    rows = named([{"member_id": 11}, {"member_id": 12}, {"member_id": 11}, {"member_id": None}])
    assert [row["member_name"] for row in rows] == ["Asha Rao", "binu", "Asha Rao", ""]
    assert lookups == [{11, 12}]


def test_a_person_outside_the_viewers_unit_stays_unnamed(lookups, monkeypatch):
    monkeypatch.setattr("apps.events.unit_scope.allowed_ids", lambda *_args: {12})
    assert [row["member_name"] for row in named([{"member_id": 11}, {"member_id": 12}])] == ["", "binu"]
    assert lookups == [{12}]


def test_a_superadmin_without_a_window_reads_a_mask(lookups, monkeypatch):
    from apps.accounts.pii_presentation import MASK
    monkeypatch.setattr("apps.accounts.pii_presentation.pii_visible", lambda *_args, **_kw: False)
    assert named([{"member_id": 11}])[0]["member_name"] == MASK


@pytest.mark.parametrize("serializer,field", [
    (PayoutRead, "recipient_name"), (PrizeShareRow, "member_name"), (PrizeTeamMember, "member_name"), (StaffClaimRow, "member_name"),
    (StaffClaimRow, "prize_name"), (OutcomeRead, "member_name"), (OutcomeRead, "prize_name"),
    (DepositRow, "member_name"), (MissingTeamChargeRead, "leader_name"), (ShortlistSignalRead, "team_name")])
def test_every_staff_list_carries_the_name(serializer, field):
    assert field in serializer().fields


def test_the_rounds_page_names_every_judge_and_marks_who_can_judge_now(lookups, monkeypatch):
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.judging import provider_values
    from apps.events.judging.people_names import judge_choices
    from apps.events.judging.serializers_read import JudgeChoice, JudgingRoundPage
    live = SimpleNamespace(filter=lambda **_kw: [SimpleNamespace(role_assignment_id=71, track_ids=[5])])
    monkeypatch.setattr(provider_values, "active_entitlements", lambda **_kw: live)
    roles = SimpleNamespace(order_by=lambda *_a: SimpleNamespace(values_list=lambda *_f: [(71, 11), (72, 12)]))
    monkeypatch.setattr(EventRoleAssignment, "objects", SimpleNamespace(filter=lambda **_kw: roles))
    rows = JudgeChoice(judge_choices(SimpleNamespace(pk=1, makerspace_id=3), actor=object()), many=True).data
    assert [dict(row) for row in rows] == [
        {"judge_role_assignment_id": 71, "name": "Asha Rao", "active": True, "track_ids": [5],
         "selectable": True, "seated_round_ids": []},
        {"judge_role_assignment_id": 72, "name": "binu", "active": False, "track_ids": [],
         "selectable": True, "seated_round_ids": []}]
    assert "judges" in JudgingRoundPage().fields


def test_a_limited_organiser_may_select_only_their_units_judges(lookups, monkeypatch):
    """unit-scope-wider-1-r2 F1: the picker offers what `require_unit_judges` accepts."""
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.judging import provider_values
    from apps.events.judging.models_definitions import JudgingPanelSeat
    from apps.events.judging.models_scoring import JudgeAssignment
    from apps.events.judging.people_names import judge_choices

    def pairs(*rows):
        found = SimpleNamespace(values_list=lambda *_f: SimpleNamespace(distinct=lambda: list(rows)))
        return SimpleNamespace(filter=lambda **_kw: found)
    monkeypatch.setattr(provider_values, "active_entitlements", lambda **_kw: SimpleNamespace(filter=lambda **_k: []))
    roles = SimpleNamespace(order_by=lambda *_a: SimpleNamespace(
        values_list=lambda *_f: [(71, 11), (72, 12), (73, 13), (74, 14)]))
    monkeypatch.setattr(EventRoleAssignment, "objects", SimpleNamespace(filter=lambda **_kw: roles))
    monkeypatch.setattr(JudgingPanelSeat, "objects", pairs((73, 5)))
    monkeypatch.setattr(JudgeAssignment, "objects", pairs((73, 6), (73, 5)))
    monkeypatch.setattr("apps.events.unit_scope.allowed_ids", lambda *_args: {11})
    rows = judge_choices(SimpleNamespace(pk=1, makerspace_id=3), actor=SimpleNamespace(pk=14))
    assert [(row["judge_role_assignment_id"], row["selectable"], row["seated_round_ids"]) for row in rows] == [
        (71, True, []), (72, False, []), (73, False, [5, 6]), (74, True, [])]
