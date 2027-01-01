"""One operation per case: who is admitted and who is refused, over real HTTP (D07 dedicated role cases).

A case names the admitted roles from the handler's own rule (never from what the route answers).  Every other
staff role must get exactly `denied` and write nothing; a plain member and another space's Space Manager get
403/404 and write nothing; a signed-out caller gets 401.  Admitted calls run in a savepoint that is rolled back,
so each admitted role meets the same subject.
"""
from dataclasses import dataclass

from django.core.cache import cache
from django.db import transaction
from rest_framework.test import APIClient

from tests.census.assertions_census_D07 import rollback_block
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import answer, clients_for
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import STORED
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client
from tests.rbac_f6_helpers import community_member

SPACE_MANAGER = frozenset({"space_manager"})
STAFF_ROLES = tuple(sorted(set(STORED) - {"member"}))
DENIED = (403, "permission_denied")
OUTSIDE = (403, 404)


@dataclass
class Subject:
    """A real object to act on.  `ok` is the answer an admitted role gets."""

    space: object
    method: str
    url: str
    ok: int
    body: object = None
    #: Named people beyond the catalogue roles (a mentor, a starter): (account, status, error code).
    people: tuple = ()


def _send(client, subject):
    cache.clear()  # a throttle never decides the answer
    call = getattr(client, subject.method.lower())
    if subject.method == "GET":
        return call(subject.url)
    return call(subject.url, subject.body or {}, format="json")


def check_roles(route, subject, admitted, *, denied=DENIED, public=False):
    away = live_space("d07-case-away", MODULE_KEYS)
    member = community_member(subject.space, "d07-case-member").user
    foreign = staff_account(away, "d07-case-foreign", "space_manager")
    actors = {role: staff_account(subject.space, "d07-case-" + role, role) for role in STAFF_ROLES}
    signed_out = APIClient()
    outsiders = (clients_for(member, subject.space)["browser"], clients_for(foreign, away)["browser"])
    clients = {role: clients_for(actor, subject.space)["browser"] for role, actor in actors.items()}
    assert admitted <= set(STAFF_ROLES), admitted

    with no_domain_writes(route_name=route):
        response = _send(signed_out, subject)
        assert response.status_code == (subject.ok if public else 401), ("signed out", answer(response))
        if not public:
            for client in outsiders:
                response = _send(client, subject)
                assert response.status_code in OUTSIDE, (route, answer(response))
            for role in sorted(set(STAFF_ROLES) - admitted):
                response = _send(clients[role], subject)
                assert answer(response) == denied, (route, role, answer(response))

    everyone = (*clients.values(), *outsiders)  # a public route answers them all alike
    for client in (everyone if public else [clients[role] for role in sorted(admitted)]):
        with rollback_block():
            response = _send(client, subject)
            assert response.status_code == subject.ok, (route, answer(response))
            transaction.set_rollback(True)

    for person, status, code in subject.people:
        with rollback_block():
            response = _send(authenticated_client(person), subject)
            assert answer(response) == (status, code), (route, person.username, answer(response))
            transaction.set_rollback(True)
