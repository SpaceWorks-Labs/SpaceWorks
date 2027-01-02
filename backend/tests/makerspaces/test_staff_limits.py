"""Decision 2240: the rule itself -- which limits lie inside a limited actor's own. No database."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import mfa_reset
from apps.makerspaces import staff_limits
from apps.makerspaces.security_settings import SPACE


class _Value:
    def __init__(self, pk, dimension_id, path):
        self.pk, self.dimension_id, self.path = pk, dimension_id, path


UNIT_IN = (["/3/"], {})
NORTH = (None, {5: ["/8/"]})


@pytest.mark.parametrize("rules,unit_path,values,inside", [
    (UNIT_IN, "/3/", {}, True),
    (UNIT_IN, "/3/9/", {}, True),        # a unit below their own
    (UNIT_IN, "/4/", {}, False),
    (UNIT_IN, "/", {}, False),
    (UNIT_IN, "", {}, False),            # no limit = the whole space, never inside
    (NORTH, "", {5: ["/8/"]}, True),
    (NORTH, "/3/", {5: ["/8/", "/8/1/"]}, True),
    (NORTH, "/3/", {5: ["/8/", "/9/"]}, False),   # one value outside is enough
    (NORTH, "/3/", {6: ["/8/"]}, False),          # another grouping says nothing about this one
    ((["/3/"], {5: ["/8/"]}), "/3/", {}, False),  # both limits apply
    ((["/3/"], {5: ["/8/"]}), "/3/", {5: ["/8/"]}, True),
])
def test_limits_stay_inside_the_actors_own(rules, unit_path, values, inside):
    assert staff_limits._inside(rules, unit_path, values) is inside


def test_an_invitation_that_reaches_further_than_its_sender_stops_working(monkeypatch):
    monkeypatch.setattr(staff_limits, "rules_for", lambda *_a: (["/3/"], {}))
    monkeypatch.setattr(staff_limits, "_resolve", lambda _space, limits: (
        _Value(limits["unit_id"], 0, f"/{limits['unit_id']}/") if limits.get("unit_id") else None, []))
    assert staff_limits.limits_for_new_staff(object(), 7, {"unit_id": 3}) == {"unit_id": 3}
    for wider in ({}, {"unit_id": 4}):
        with pytest.raises(PermissionDenied) as refusal:
            staff_limits.limits_for_new_staff(object(), 7, wider)
        assert refusal.value.detail["code"] == "unit_scope_forbids"


def test_an_invitation_for_a_removed_unit_never_opens_the_whole_space(monkeypatch):
    monkeypatch.setattr(staff_limits, "rules_for", lambda *_a: None)
    monkeypatch.setattr(staff_limits, "_resolve", lambda *_a: None)
    with pytest.raises(PermissionDenied):
        staff_limits.limits_for_new_staff(object(), 7, {"unit_id": 3})


def test_whole_space_staff_are_not_narrowed(monkeypatch):
    monkeypatch.setattr(staff_limits, "rules_for", lambda *_a: None)
    rows = object()
    assert staff_limits.narrow_staff_rows(rows, object(), 7) is rows
    assert staff_limits.narrow_invitations(rows, object(), 7) is rows
    assert staff_limits.limits_of(object(), 7) == {} and staff_limits.visible_user_ids(object(), 7) is None
    assert staff_limits.limit_names(object(), 7) == []


def test_a_limited_manager_resets_no_second_factor(monkeypatch):
    actor, person, space = SimpleNamespace(pk=1), SimpleNamespace(pk=2), SimpleNamespace(pk=7)
    monkeypatch.setattr("apps.accounts.staff_identity.is_person", lambda _user: True)
    monkeypatch.setattr("apps.accounts.platform_authority.is_platform_superadmin", lambda _user: False)
    monkeypatch.setattr("apps.makerspaces.security_settings.editor_via", lambda *_a: SPACE)
    monkeypatch.setattr(staff_limits, "is_limited", lambda *_a: True)
    assert mfa_reset.rule_for(actor, person, space) is None
    monkeypatch.setattr("apps.accounts.platform_authority.is_platform_superadmin", lambda _user: True)
    assert mfa_reset.rule_for(actor, person, space) == mfa_reset.RULE_SUPERADMIN
