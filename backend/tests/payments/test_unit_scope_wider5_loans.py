"""unit-scope-wider-5 F7 (decision 2297): a finance-only reader limited to a unit reads only that unit's loans."""
import pytest

from apps.accounts import rbac
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit, StaffUnitScope
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_loan_payments import quiet_storage_and_stripe  # noqa: F401
from tests.makerspaces.l4_helpers import features_on
from tests.payments.pricing.helpers import client, pricing_space
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import make_issued_request, make_product

pytestmark = pytest.mark.django_db


def test_a_limited_finance_reader_gets_404_for_another_units_loan(monkeypatch):
    space, _ = pricing_space("w5-f7")
    features_on(space, "units", "unit_scoped_staff")
    boss = staff_account(space, "w5f7-boss", "space_manager")
    finance = staff_account(space, "w5f7-fin", "event_manager")
    seat = MakerspaceMembership.staff_tracks.get(makerspace=space, user=finance)
    # Only Space Manager holds view_finance in the fixed role catalogue, and it also issues and returns.
    # The guard is for a reader with view_finance alone, so that one answer is supplied here.
    real_can = rbac.can

    def can(actor, action, makerspace_id=None):
        if actor.pk == finance.pk and action == rbac.Action.VIEW_FINANCE:
            return True
        return real_can(actor, action, makerspace_id)

    monkeypatch.setattr(rbac, "can", can)
    unit = MemberUnit.objects.create(makerspace=space, code="A", name="A", slug="a", path="/A/")
    StaffUnitScope.objects.create(makerspace=space, unit=unit, membership=seat)
    near = community_member(space, "w5f7-near")
    MembershipUnit.objects.create(makerspace=space, membership=near, unit=unit)
    far = community_member(space, "w5f7-far")
    loans = {}
    for member in (near, far):
        loan = make_issued_request(space, boss, [(make_product(space, name=f"Tool {member.pk}"), 1)])
        HardwareRequest.objects.filter(pk=loan.pk).update(requester=member.user)
        loans[member.pk] = loan.pk

    def status(actor, member, tail):
        return client(actor).get(f"/api/v1/admin/makerspace/{space.pk}/requests/{loans[member.pk]}/{tail}").status_code

    for tail in ("charges", "fee-waivers"):
        assert status(finance, far, tail) == 404, tail
        assert status(boss, far, tail) == 200, tail
        assert status(finance, near, tail) == 200, tail
