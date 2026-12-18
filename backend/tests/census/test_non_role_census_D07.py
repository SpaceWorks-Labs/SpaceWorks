"""Decision 1064: token / station / own-account / platform-gate routes are decided by no tenant role (proof over HTTP).

`adapters/d07_non_role.NON_ROLE_ROUTES` lists the routes `route_class` files under a staff class although no tenant action
gates them. The premise is proved against the live route, on both transports, with an empty body and the URL's placeholder
credential: every STAFF-role actor (the eleven catalogue roles other than `member`) gets the identical answer, so no tenant
action is consulted; the answer is pinned in `EXPECTED` per (route, transport, actor group); and an anonymous caller reaches
the handler only for the credential kinds that are anonymous (`public`, `token`), otherwise it is refused 401/403.
"""
import pytest
from rest_framework.test import APIClient

from tests.census.adapters.d07_non_role import ANONYMOUS_OPEN, NON_ROLE_ROUTES
from tests.census.inventory_census_D07 import answer, operations, send, staff
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (fixture the role world builds on)
from tests.census.test_role_matrix_census_D07 import matrix_external_doubles, role_matrix_world  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]
REFUSED, NOT_FOUND, BAD_INPUT, UNAUTHENTICATED = (403, "permission_denied"), (404, "not_found"), (400, None), (401, "not_authenticated")


# route name -> (verbs, {"staff": .., "member": .., "anonymous": ..} on the browser, the one answer on a native session).
# A placeholder credential (the URL token / station token is a missing value) is answered before any role is consulted: that
# is the premise. A route that needs a LIVE station session or hosted-IdP token to get further is covered by its own suites.
_PINS = {
    "auth-organization-invitation-redeem": ("POST", {"staff": BAD_INPUT, "member": BAD_INPUT, "anonymous": UNAUTHENTICATED}, REFUSED),
    "backup-recovery-state": ("GET POST", {"staff": REFUSED, "member": REFUSED, "anonymous": UNAUTHENTICATED}, REFUSED),
    "booking-staff-invite-redeem": ("POST", {"staff": BAD_INPUT, "member": BAD_INPUT, "anonymous": UNAUTHENTICATED}, REFUSED),
    "event-staff-invite-redeem": ("POST", {"staff": BAD_INPUT, "member": BAD_INPUT, "anonymous": UNAUTHENTICATED}, REFUSED),
    "kiosk-station-command-online": ("POST", {"staff": NOT_FOUND, "member": NOT_FOUND, "anonymous": UNAUTHENTICATED}, REFUSED),
    "kiosk-station-evidence-prepare": ("POST", {"staff": NOT_FOUND, "member": NOT_FOUND, "anonymous": UNAUTHENTICATED}, REFUSED),
    "kiosk-station-operator-lease": ("POST DELETE", {"staff": NOT_FOUND, "member": NOT_FOUND, "anonymous": UNAUTHENTICATED}, REFUSED),
    "kiosk-station-work-package": ("POST", {"staff": NOT_FOUND, "member": NOT_FOUND, "anonymous": UNAUTHENTICATED}, REFUSED),
    "maintenance-feed-calendar": ("GET", {"staff": NOT_FOUND, "member": NOT_FOUND, "anonymous": NOT_FOUND}, NOT_FOUND),
    "payment-document-download": ("GET", {"staff": REFUSED, "member": REFUSED, "anonymous": UNAUTHENTICATED}, REFUSED),
    "social-hosted-exchange": ("POST", {"staff": BAD_INPUT, "member": BAD_INPUT, "anonymous": BAD_INPUT}, REFUSED),
    "social-hosted-link": ("POST", {"staff": BAD_INPUT, "member": BAD_INPUT, "anonymous": UNAUTHENTICATED}, REFUSED),
    "tenant-bootstrap": ("GET", {"staff": (404, None), "member": REFUSED, "anonymous": (404, None)}, REFUSED),
}
# (route name, verb, transport) -> {"staff": (status, code), "member": (status, code)[, "anonymous": (status, code)]}
EXPECTED = {(name, verb, "browser"): browser for name, (verbs, browser, _native) in _PINS.items() for verb in verbs.split()}
EXPECTED.update({(name, verb, "native"): {"staff": native, "member": native}
                 for name, (verbs, _browser, native) in _PINS.items() for verb in verbs.split()})


def non_role_ops():
    return [op for op in operations() if staff(op) and op.bare_name in NON_ROLE_ROUTES]


def anonymous(op, world):
    client = APIClient()
    client.credentials(HTTP_ORIGIN="http://localhost:5000")
    return send(client, op, tenant=world.home.pk, body={})


@pytest.mark.parametrize("op", [pytest.param(op, id=op.method + ":" + op.path) for op in non_role_ops()])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_no_tenant_role_changes_the_answer_of_a_non_role_route(op, transport, role_matrix_world):
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
    world = role_matrix_world
    answers = {}
    for slug, pair in world.transports.items():
        before = domain_audit_count()
        with no_domain_writes(route_name=op.bare_name):
            response = send(pair[transport], op, tenant=world.home.pk, body={})
        assert domain_audit_count() == before, "a non-role probe wrote an audit row"
        answers[slug] = answer(response)
    staff_answers = {value for slug, value in answers.items() if slug != "member"}
    assert len(staff_answers) == 1, (op.key, transport, "a tenant role changed the answer", answers)
    seen = {"staff": staff_answers.pop(), "member": answers["member"]}
    if transport == "browser":
        seen["anonymous"] = answer(anonymous(op, world))
        reached = seen["anonymous"][0] not in (401, 403)
        assert reached is (NON_ROLE_ROUTES[op.bare_name][0] in ANONYMOUS_OPEN), (op.key, seen)
    expected = EXPECTED.get((op.bare_name, op.method, transport))
    assert expected == seen, (op.key, transport, "pin the observed answers", seen)


def test_every_non_role_route_has_a_live_operation_and_pinned_answers():
    live = {op.bare_name for op in non_role_ops()}
    assert live == set(NON_ROLE_ROUTES)
    assert {(name, method, transport) for name, method, transport in EXPECTED} == {
        (op.bare_name, op.method, transport) for op in non_role_ops() for transport in ("browser", "native")}
