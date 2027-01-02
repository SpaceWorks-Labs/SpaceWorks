"""FIX-W6-B: authorize BEFORE validating the body on the adapter staff routes (decisions 593, 733).

A plain member of the space used to get a 400 that disclosed the body schema. Now (733) a member, a borrower and a
caller from another space all get the byte-identical 404 an id that does not exist gets, and STAFF standing without
MANAGE_DEVICES gets 403 `permission_denied` (593). Only after authority passes does the body validate (a manager
sending a wrong body still gets the 400).
"""
from uuid import uuid4

import pytest
from django.urls import reverse

from tests.devices.route_world_cx11b_g3 import world
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_isolation import cx11b_isolated_phase  # noqa: F401
from tests.return_helpers import make_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("cx11b_isolated_phase")]

# (route name, method, target) where target is the pointer binding, the dispatch binding or the adapter device.
ROUTES = [
    ("admin-adapter-aim", "post", "pointer"),
    ("admin-adapter-poses", "put", "pointer"),
    ("admin-adapter-poses", "delete", "pointer"),
    ("admin-adapter-job-create", "post", "binding"),
    ("admin-adapter-config-versions", "post", "device"),
    ("admin-adapter-webhook", "put", "device"),
    ("admin-adapter-jog", "post", "pointer"),
    ("admin-adapter-indicate", "post", "pointer"),
    ("admin-adapter-watch-create", "post", "binding"),
]


def _send(client, name, method, pk):
    # An unknown field is refused by every one of these bodies, also where each field is optional.
    return getattr(client, method)(reverse(f"devices:{name}", args=[pk]), {"unexpected": True}, format="json")


@pytest.mark.parametrize("name,method,target", ROUTES, ids=lambda v: str(v))
def test_member_gets_403_foreign_equals_missing_manager_gets_400(name, method, target):
    w = world(False, pointer=True)
    machine_binding = type(w.binding).objects.filter(device=w.device, machine__isnull=False).first()
    pk = {"pointer": w.binding.pk, "binding": machine_binding.pk, "device": w.device.pk}[target]
    handover = make_member("fw6b-handover", w.space, membership_role="handover")
    refused = _send(client_for(handover, w.space, False), name, method, pk)
    assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")
    missing = _send(w.foreign, name, method, uuid4())
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    for outsider in (client_for(w.member, w.space, False), w.foreign):  # plain member / foreign tenant: concealed
        answer = _send(outsider, name, method, pk)
        assert (answer.status_code, answer.json()) == (missing.status_code, missing.json())
    assert _send(w.client, name, method, pk).status_code == 400  # authority passed, THEN the wrong body is refused


@pytest.mark.parametrize("name,method,extra", [("admin-adapter-credentials", "post", []),
                                              ("admin-adapter-type-profile", "put", [1])])
def test_space_routes_conceal_their_body_schema_from_another_tenant(name, method, extra):
    w = world(False, pointer=True)
    url = reverse(f"devices:{name}", args=[w.space.pk, *extra])
    answer = getattr(w.foreign, method)(url, {}, format="json")
    assert (answer.status_code, answer.json()["code"]) == (404, "not_found")
