"""unit-scope-2 F3 (decisions 2240, 2252): the machine reach of staff outside the unit does not exist for a lead."""
import pytest
from django.urls import reverse

from apps.makerspaces.models import MakerspaceMembership
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space
from tests.test_machine_service_workflow import machine
from tests.unit_scope_helpers import confine, units

pytestmark = pytest.mark.django_db(transaction=True)


def test_machine_reach_of_other_units_staff_is_neither_read_nor_set():
    space = make_space("us2-reach")
    space.enabled_modules = sorted({*(space.enabled_modules or []), "machines"})
    space.save(update_fields=["enabled_modules"])
    boss, lead = staff_account(space, "reach-boss"), staff_account(space, "reach-lead")
    kind = machine(space).machine_type
    rows = {}
    for name in ("in", "out", "all"):
        user = staff_account(space, f"reach-{name}", "machine_manager")
        rows[name] = MakerspaceMembership.staff_tracks.get(makerspace=space, user=user)
    url = lambda name: reverse("admin-membership-machine-scope",
                               kwargs={"makerspace_id": space.pk, "membership_id": rows[name].pk})
    api, whole = authenticated_client(lead), authenticated_client(boss)
    assert api.get(url("all")).status_code == 200  # no unit limits yet: as before

    inside, outside = units(space)
    confine(space, lead, inside), confine(space, rows["in"].user, inside), confine(space, rows["out"].user, outside)
    body = {"machine_type_ids": [kind.pk]}
    for name in ("out", "all"):
        assert api.get(url(name)).status_code == 404
        assert api.put(url(name), body, format="json").status_code == 404
        assert whole.get(url(name)).json()["machine_type_ids"] == []
    assert api.put(url("in"), body, format="json").status_code == 200
    assert whole.put(url("out"), body, format="json").status_code == 200
