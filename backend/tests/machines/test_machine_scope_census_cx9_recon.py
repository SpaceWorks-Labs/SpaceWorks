"""CX9 C6 cell 118 (machines): machine reach on every machine-pk route, by role and link kind.

Population (drift-guarded): every resolver route named ``admin-machine-*`` whose only path argument
is the machine ``pk`` (``ROUTES``, with its HTTP methods read from the view class).
Matrix: link kind {none, type link, individual-machine link, link to a sibling only} x the fixed
roles. A machine manager reaches the machine exactly through a type or individual link; no link
or a sibling-only link is refused with the exact pair and writes nothing; the space manager reaches
every machine; every other fixed role (even with a type link) is refused on every mutation.
Service-state blocking and immutable usage/audit history are cited exact proofs.
"""
import pytest
from django.urls import URLResolver, get_resolver, reverse

from apps.audit.models import AuditLog
from apps.machines.models import Machine, MachineDowntime, MachineType
from apps.machines.models_membership_scope import MembershipMachineScope
from apps.makerspaces.models import MakerspaceMembership
from apps.warranty.models import Warranty
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.fixed_roles.helpers import staff_account
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.test_cross_audit_session_scope_cx9_wp2 import ROLES
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]
METHODS = ("get", "post", "put", "patch", "delete")
ROUTE_NAMES = frozenset({  # pinned; each route's methods are read live from its view class
    "admin-machine-detail", "admin-machine-image", "admin-machine-publicity", "admin-machine-set-status",
    "admin-machine-downtime", "admin-machine-lockout", "admin-machine-retire", "admin-machine-unretire",
    "admin-machine-usage", "admin-machine-consumables", "admin-machine-consumable-candidates",
    "admin-machine-operators", "admin-machine-operator-candidates", "admin-machine-document-presign",
    "admin-machine-documents", "admin-machine-error-logs", "admin-machine-open-access",
    "admin-machine-usage-candidates", "admin-machine-warranty", "admin-machine-required-quiz",
    "admin-machine-tagout", "admin-machine-tagout-release",  # safety.tagout, b246a8aa5
})
REFUSED = (404, "not_found")
STAFF_WITHOUT_ACTION = (403, "permission_denied")  # 593(1)/744: staff standing without manage_machines, after the module gate
WARRANTY = "admin-machine-warranty"  # In-space reach has its own contract (CENSUS-D14-3, 665cac01a).
CITED = {
    "service_state_blocks_new_use": ("tests/machines/test_machine_scope_audit_0120.py::test_a_job_cannot_start_on_a_machine_held_by_a_live_member_session", ()),
    "service_state_other_type": ("tests/machines/test_machine_scope_audit_0120.py::test_service_state_never_writes_into_another_types_issue", ()),
    "usage_history_immutable": ("tests/machines/test_cross_audit_session_immutability_cx9_wp2.py::test_session_history_rejects_every_raw_rewrite_and_keeps_money_exact", ()),
    "final_session_rewrites": ("tests/machines/test_cross_audit_session_scope_cx9_wp2.py::test_final_session_refuses_every_rewrite_without_usage_payment_or_audit_growth", ()),
    "job_decisions_every_role": ("tests/machines/test_cross_audit_session_scope_cx9_wp2.py::test_job_decision_exact_permission_for_each_fixed_role", ()),
}


def _live_routes():
    found = {}

    def walk(patterns):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                walk(pattern.url_patterns)
            elif (pattern.name or "").startswith("admin-machine") and set(pattern.pattern.converters) == {"pk"} \
                    and "machines/<int:pk>" in str(pattern.pattern):
                view = getattr(pattern.callback, "view_class", None)
                found[pattern.name] = tuple(m for m in METHODS if view is not None and hasattr(view, m))
    walk(get_resolver().url_patterns)
    return found


ROUTES = None


def _routes(include_warranty=False):
    global ROUTES
    ROUTES = ROUTES or _live_routes()
    return {name: methods for name, methods in ROUTES.items() if include_warranty or name != WARRANTY}


def test_every_machine_pk_route_is_in_the_matrix():
    assert set(_live_routes()) == ROUTE_NAMES, "A new machine-pk route must join the reach matrix"
    for citation, oracles in CITED.values():
        assert_cited(citation, *oracles)


def _world(link, slug="machine_manager"):
    w = member_world(False)
    sibling = Machine.objects.create(makerspace=w.space, machine_type=w.kind, name="Unlinked sibling")
    actor = staff_account(w.space, f"recon-reach-{slug}-{link}", slug, machine_types=(w.kind,) if link == "type" else ())
    if link in {"individual", "sibling"} and slug != "member":
        MembershipMachineScope.objects.create(
            membership=MakerspaceMembership.staff_tracks.get(user=actor, makerspace=w.space),
            machine=w.machine if link == "individual" else sibling)
    return w, client_for(actor, w.space, False)


def _state(machine):
    return (
        list(Machine.objects.filter(pk=machine.pk).values()),
        list(MachineDowntime.objects.filter(machine=machine).order_by("pk").values()),
        list(Warranty.objects.filter(machine=machine).values()),
        AuditLog.objects.count(),
    )


@pytest.mark.parametrize("link,reaches", [("none", False), ("type", True), ("individual", True), ("sibling", False)])
def test_machine_manager_reach_is_exact_on_every_read_route(link, reaches):
    w, client = _world(link)
    for name, methods in _routes().items():
        if "get" not in methods:
            continue
        response = client.get(reverse(name, args=[w.machine.pk]))
        if reaches:
            assert response.status_code == 200, (name, response.status_code)
        else:
            assert response_pair(response) == REFUSED, (name, response.status_code, getattr(response, "data", None))


@pytest.mark.parametrize("link", ["none", "sibling"])
def test_machine_manager_without_reach_is_refused_on_every_mutation_and_writes_nothing(link):
    w, client = _world(link)
    for name, methods in _routes().items():
        for method in methods:
            if method == "get":
                continue
            before = _state(w.machine)
            response = getattr(client, method)(reverse(name, args=[w.machine.pk]), {}, format="json")
            assert response_pair(response) == REFUSED, (name, method, response.status_code)
            assert _state(w.machine) == before, (name, method)


def test_space_manager_reaches_every_read_route_without_any_link():
    w, client = _world("none", "space_manager")
    for name, methods in _routes(include_warranty=True).items():
        if "get" in methods:
            assert client.get(reverse(name, args=[w.machine.pk])).status_code == 200, name


@pytest.mark.parametrize("role", [r for r in ROLES if r not in {"space_manager", "machine_manager"}])
def test_roles_without_machine_authority_are_refused_on_every_mutation_even_with_a_type_link(role):
    # Decision 744 (593(1)): staff without manage_machines get 403; a member keeps the 404 (733).
    expected = REFUSED if role == "member" else STAFF_WITHOUT_ACTION
    w, client = _world("type" if role != "member" else "none", role)
    for name, methods in _routes().items():
        for method in methods:
            if method == "get":
                continue
            before = _state(w.machine)
            response = getattr(client, method)(reverse(name, args=[w.machine.pk]), {}, format="json")
            assert response_pair(response) == expected, (role, name, method, response.status_code)
            assert _state(w.machine) == before, (role, name, method)


@pytest.mark.parametrize("link,method", [("none", "get"), ("sibling", "get"), ("none", "put"), ("sibling", "put")])
def test_warranty_route_refuses_an_out_of_reach_machine_like_every_other_machine_route(link, method):
    w, client = _world(link)
    foreign_type = MachineType.objects.create(makerspace=w.other, slug="foreign-type", name="Foreign type")
    foreign_machine = Machine.objects.create(makerspace=w.other, machine_type=foreign_type, name="Foreign machine")
    missing_pk = foreign_machine.pk + 1
    assert not Machine.objects.filter(pk=missing_pk).exists()
    request = getattr(client, method)
    before = _state(w.machine)
    with no_domain_writes():
        outside_reach = request(reverse(WARRANTY, args=[w.machine.pk]), {}, format="json")
        foreign = request(reverse(WARRANTY, args=[foreign_machine.pk]), {}, format="json")
        missing = request(reverse(WARRANTY, args=[missing_pk]), {}, format="json")
    assert response_pair(outside_reach) == (403, "permission_denied")
    assert response_pair(foreign) == response_pair(missing) == REFUSED
    assert foreign.content == missing.content
    assert _state(w.machine) == before
