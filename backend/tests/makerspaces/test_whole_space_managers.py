"""unit-scope-3 L1: a manager limited to part of a space never replaces the last one of the whole space (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace as Row

import pytest

from apps.accounts import account_deletion_blockers, staff_account_policy as policy
from apps.accounts.staff_account_policy import StaffRoleRefused
from apps.groupings import assign as grouping_assign
from apps.makerspaces import member_unit_assign, member_unit_scope, staff_limit_release, staff_limits
from apps.makerspaces import whole_space_managers as rule
from apps.makerspaces.models import MakerspaceMembership


class Rows(list):
    def filter(self, *args, **kwargs):
        return self

    def __getattr__(self, name):
        if name in {"select_for_update", "select_related", "prefetch_related", "order_by", "exclude"}:
            return lambda *args, **kwargs: self
        raise AttributeError(name)

    def first(self):
        return self[0] if self else None

    def values_list(self, *args, **kwargs):
        return [row.pk for row in self]


def person(pk):
    user = Row(pk=pk, is_active=True, access_status="active", is_tenant_dump_stub=False, retired_at=None)
    return Row(pk=pk, user=user, user_id=pk, makerspace_id=7, status="active")


BOSS, LEAD, SECOND = person(1), person(2), person(3)


@pytest.fixture
def space(monkeypatch):
    """Boss: the whole space. Lead: limited to a unit. `people` are the managers there are."""
    state = Row(people=[BOSS, LEAD], limited={LEAD.pk}, org=False)
    monkeypatch.setattr(rule, "managers", lambda space_id: list(state.people))
    monkeypatch.setattr(staff_limits, "is_limited", lambda user, space_id, *_rest: user.pk in state.limited)
    monkeypatch.setattr(member_unit_scope, "_org_confers", lambda *args: state.org)
    return state


def refused(call, *args):
    with pytest.raises(StaffRoleRefused) as refusal:
        call(*args)
    assert refusal.value.status_code == 409 and refusal.value.detail["code"] == "last_manager"
    return refusal.value.detail["detail"]


def test_only_another_whole_space_manager_replaces_one(space):
    assert rule.missing_after(BOSS) == "whole"
    assert rule.missing_after(LEAD) == ""
    space.people = [BOSS, LEAD, SECOND]
    assert rule.missing_after(BOSS) == ""
    space.people = [LEAD]
    assert rule.missing_after(LEAD) == "any"


def test_the_deletion_check_says_what_to_do_first(space, monkeypatch):
    monkeypatch.setattr(MakerspaceMembership, "staff_tracks", Rows([BOSS]))
    monkeypatch.setattr(account_deletion_blockers.rbac, "actions_for_membership", lambda row: {"manage_makerspace"})
    monkeypatch.setattr(account_deletion_blockers, "blocker", lambda code, **fields: {"code": code, **fields})
    [row] = account_deletion_blockers._manager_blockers(BOSS.user)
    assert row["code"] == "last_manager" and "Remove the limit" in row["detail"]
    space.people.append(SECOND)
    assert list(account_deletion_blockers._manager_blockers(BOSS.user)) == []


def test_removal_and_demotion(space, monkeypatch):
    monkeypatch.setattr(MakerspaceMembership, "staff_tracks", Rows([BOSS, LEAD]))
    monkeypatch.setattr(policy, "role_keys", lambda row: ["space_manager"])
    assert "remove another manager's limit" in refused(policy.protect_last_manager, Row(pk=7), BOSS)
    policy.protect_last_manager(Row(pk=7), LEAD)
    space.people.append(SECOND)
    policy.protect_last_manager(Row(pk=7), BOSS)


def test_a_new_limit(space):
    refused(rule.refuse_limit, BOSS)
    rule.refuse_limit(LEAD)      # limited already
    rule.refuse_limit(SECOND)    # no manager
    space.org = True             # an organization grant lifts every limit, so this one confines nobody
    rule.refuse_limit(BOSS)


def test_the_grouping_limit_screen_asks(space, monkeypatch):
    monkeypatch.setattr(grouping_assign.transaction, "atomic", nullcontext)
    monkeypatch.setattr(grouping_assign.unit_scope, "require_space_wide", lambda *args: None)
    monkeypatch.setattr(MakerspaceMembership, "staff_tracks", Rows([BOSS]))
    monkeypatch.setattr(grouping_assign, "locked_space", lambda pk: Row(pk=pk))
    monkeypatch.setattr(grouping_assign, "require_membership_feature_locked", lambda *args: None)
    value = Row(pk=4, archived_at=None, dimension=Row(archived_at=None), path="/4/")
    monkeypatch.setattr(grouping_assign.GroupingValue, "objects", Rows([value]))
    monkeypatch.setattr(grouping_assign.StaffGroupingScope, "objects", Rows())
    refused(grouping_assign.set_staff_scope, "root", BOSS, [4])


def test_the_unit_limit_screen_asks(space, monkeypatch):
    staff = Row(**vars(BOSS), makerspace=Row(pk=7))
    monkeypatch.setattr(member_unit_assign.transaction, "atomic", nullcontext)
    monkeypatch.setattr(member_unit_assign.scope, "require_space_wide", lambda *args: None)
    monkeypatch.setattr(member_unit_assign, "require_membership_feature_locked", lambda *args: None)
    monkeypatch.setattr(member_unit_assign, "_locked", lambda place: place)
    monkeypatch.setattr(member_unit_assign, "_live_unit", lambda *args: Row(pk=4))
    monkeypatch.setattr(MakerspaceMembership, "staff_tracks", Rows([staff]))
    monkeypatch.setattr(member_unit_assign.StaffUnitScope, "objects", Rows())
    refused(member_unit_assign.set_staff_unit_scope, "root", staff, 4)


def test_a_suspension_names_the_space_and_the_emergency_way(space, monkeypatch):
    monkeypatch.setattr(MakerspaceMembership, "staff_tracks", Rows([BOSS]))
    place = Row(pk=7, name="Forge", archived_at=None, lifecycle_state="active")
    text = refused(rule.refuse_suspension, BOSS.user, [place])
    assert "Forge" in text and "disable the account" in text
    space.people.append(SECOND)
    rule.refuse_suspension(BOSS.user, [place])


UNITS = (["membership"], ["membership.units", "membership.unit_scoped_staff"])


def test_stored_limits_may_not_confine_every_manager_when_switched_on(space, monkeypatch):
    from apps.makerspaces.models_member_units import StaffUnitScope
    monkeypatch.setattr(StaffUnitScope, "objects", Rows([BOSS, LEAD]))
    space.limited = set()  # the switches are off, so no limit applies yet
    place = Row(pk=7, enabled_modules=["membership"], enabled_features=[])
    refused(staff_limit_release.require_staff_limits_confirmed, place, *UNITS, True)
    space.people.append(SECOND)
    staff_limit_release.require_staff_limits_confirmed(place, *UNITS)
