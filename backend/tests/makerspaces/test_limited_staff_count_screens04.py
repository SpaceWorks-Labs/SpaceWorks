"""screens-04 F4 (decision 2200): the member-units list says how many staff a unit limit confines."""
from types import SimpleNamespace

import pytest

from apps.admin_api.serializers_member_units import MemberUnitListSerializer
from apps.makerspaces import member_unit_scope as scope
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, StaffUnitScope
from tests.makerspaces import test_backend_b06 as b06


@pytest.mark.parametrize("on, expected", (((), 0), (("units",), 0), (("units", "unit_scoped_staff"), 3)))
def test_counts_only_while_the_limits_apply(monkeypatch, on, expected):
    rows = SimpleNamespace(filter=lambda **_: SimpleNamespace(count=lambda: 3))
    monkeypatch.setattr(scope, "membership_feature_on", lambda _space, key: key in on)
    monkeypatch.setattr(scope, "StaffUnitScope", SimpleNamespace(objects=rows))
    assert scope.limited_staff_count(object()) == expected


def test_the_field_is_documented_and_nullable():
    assert MemberUnitListSerializer().fields["limited_staff"].allow_null is True


@pytest.mark.django_db
def test_the_list_reports_the_count_to_space_wide_staff_only():
    space = b06._ready("s04-units")
    boss = b06.staff_account(space, "s04-wide", "space_manager")
    lead = b06.staff_account(space, "s04-lead", "space_manager")
    unit = MemberUnit.objects.create(makerspace=space, code="IN", name="Inside", slug="inside", path="/IN/")
    StaffUnitScope.objects.create(makerspace=space, unit=unit,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=space, user=lead))
    path = f"/api/v1/admin/makerspaces/{space.pk}/member-units"
    assert b06.authenticated_client(boss).get(path).data["limited_staff"] == 1
    assert b06.authenticated_client(lead).get(path).data["limited_staff"] is None
