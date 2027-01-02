"""B04 F1/F5 (decision 2196): unit-limited event staff see and act on their own unit only."""
import pytest
from django.http import Http404

from apps.events import unit_scope
from apps.events.models import EventRegistration
from apps.events.views_admin_event_detail import _manageable_registration
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit, StaffUnitScope
from tests.accounts.account_factories import grant_staff_role
from tests.events.collab_helpers import make_member
from tests.events.orders_helpers import l6_space, verified
from tests.events.test_registration_queue_a22 import _event

pytestmark = pytest.mark.django_db


def test_out_of_unit_registrations_answer_like_missing_ones():
    space = l6_space("unit-scope-b04")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"member_accounts", "membership"})
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    reader = verified("unit-limited")
    staff = grant_staff_role(reader, space, role_slug="event_manager")
    unit = MemberUnit.objects.create(makerspace=space, name="North", slug="north", code="N", path="/N/")
    StaffUnitScope.objects.create(makerspace=space, membership=staff, unit=unit)
    inside, outside = make_member(space, "inside"), make_member(space, "outside")
    MembershipUnit.objects.create(makerspace=space, unit=unit,
                                  membership=MakerspaceMembership.objects.get(makerspace=space, user=inside))
    event = _event(space, "Scoped")
    rows = {member: EventRegistration.objects.create(event=event, member=member, name=member.username,
            email=member.email, status="registered", registration_audience="accounts") for member in (inside, outside)}

    assert _manageable_registration(reader, rows[inside].pk).pk == rows[inside].pk
    with pytest.raises(Http404):
        _manageable_registration(reader, rows[outside].pk)
    narrowed = unit_scope.narrow(EventRegistration.objects.filter(event=event), reader, space.pk, "member_id")
    assert [row.pk for row in narrowed] == [rows[inside].pk]
