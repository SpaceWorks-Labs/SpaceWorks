"""unit-scope-4 F5 (decisions 2204, 2219): the printer report's money of every unit needs a whole-space role."""
import pytest
from django.urls import reverse

from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space
from tests.unit_scope_helpers import confine, refused, units

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_limited_manager_reads_the_machine_report_but_not_the_printer_money():
    space = make_space("us4-money")
    space.enabled_modules = sorted({*(space.enabled_modules or []), "machines", "machine_service", "reports"})
    space.save(update_fields=["enabled_modules"])
    boss, lead = staff_account(space, "money-boss"), staff_account(space, "money-lead")
    url = reverse("admin-makerspace-machine-service-report", kwargs={"makerspace_id": space.pk})
    api, whole, printers = authenticated_client(lead), authenticated_client(boss), {"machine_type": "3d_printer"}
    assert api.get(url, printers).status_code == 200  # no unit limits yet: as before
    confine(space, lead, units(space)[0])
    assert refused(api.get(url, printers))
    assert api.get(url).status_code == 200
    assert whole.get(url, printers).status_code == 200
