"""D11: every one of the newer writes is judged by the closed-space gate (no database)."""
import pytest
from django.urls import resolve, reverse

from apps.tenant_migration.http_tenant_resolution import declaration_for
from tests.space_controls.test_machine_stops_s02b import STATES, space_in, through_the_gate

pytestmark = [pytest.mark.area_platform]
SPACE_ROUTES = {
    "admin-guest-invitation-withdraw": (1, 1), "machine-materials": (1,), "admin-machine-service-public-printer-queue": (1,),
    "admin-member-data-export": (1, 1), "admin-member-data-export-download": (1, 1, "00000000-0000-0000-0000-000000000000"),
    "admin-member-erasure-record": (1, 1), "admin-minor-guardian-link": (1, 1), "admin-walk-in-account-link": (1, 1),
    "admin-member-card-print-face": (1,), "admin-staff-card-print-face": (1,), "hardware_requests:request-declare-lost": (1,),
    "admin-bookable-space-reactivate": (1,), "stocktake-cancel": (1,), "stocktake-count-line-delete": (1, 1),
    "member-event-registration-answers": (1, 1), "member-ticket-transfer": (1, 1), "member-guardian-consents": (1,),
    "member-guardian-leave": (1, 1), "report-schedule-take-over": (1,), "member-guest-invitation-accept": (1, 1), "member-sponsored-invite-withdraw": (1,),
}
METHODS = {"stocktake-count-line-delete": "delete", "member-ticket-transfer": "delete",
           "member-event-registration-answers": "patch"}
#: Ending something about yourself, and serving a request about one's own data (decisions 2362, personal_rights).
OPEN_PAUSED = {"member-guardian-leave"}
OPEN_READ_ONLY = OPEN_PAUSED | {"admin-member-data-export", "admin-member-data-export-download", "admin-member-erasure-record"}


@pytest.mark.parametrize("name", SPACE_ROUTES)
def test_the_route_names_its_space_to_the_gate(name):
    method = METHODS.get(name, "post")
    declaration = declaration_for(resolve(reverse(name, args=SPACE_ROUTES[name])), method.upper())
    assert declaration is not None and declaration.tenant_scoped


@pytest.mark.parametrize("name", SPACE_ROUTES)
@pytest.mark.parametrize("state, open_routes", [("paused", OPEN_PAUSED), ("read-only", OPEN_READ_ONLY)])
def test_a_closed_space_refuses_all_but_a_persons_own_rights(monkeypatch, name, state, open_routes):
    plain = name.split(":")[-1]
    with space_in(STATES[state][0]):
        reached = through_the_gate(monkeypatch, plain, {}, method=METHODS.get(name, "post"))[0]
    assert reached is (name in open_routes)
