"""GAP-MACH2 tenancy sweep: device and adapter STAFF routes, foreign id vs missing id (decisions 1168/1150).

Two real enrolled-adapter tenants (home and foreign) built from the shared adapter case; the home manager calls each
route with the foreign object's id and with a missing id.
"""
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.devices.models import AdapterBinding
from tests.devices import route_world_cx11b_g3 as rw
from tests.flows.sweep_tenancy_support_gmach import prove_tenancy
from tests.parity_0120.adapter_api.adapter_case import adapter_case, plain_member

pytestmark = pytest.mark.django_db
HOME, FM = "home_makerspace", "foreign_makerspace"
B, D = {"pk": "foreign:binding"}, {"pk": "foreign:device"}
# (route name, METHOD, spec {url param: token}, body)
CASES = [
    ("admin-adapter-aim", "POST", B, {}),
    ("admin-adapter-binding-command", "POST", B, {"capability": "control", "command": "pause", "params": {}}),
    ("admin-adapter-binding-config", "PUT", B, {"auto_off_idle_minutes": 17}),
    ("admin-adapter-binding-detail", "DELETE", B, None),
    ("admin-adapter-indicate", "POST", B, {}),
    ("admin-adapter-job-create", "POST", B, {}),
    ("admin-adapter-jog", "POST", B, {}),
    ("admin-adapter-log-bundle", "POST", B, {}),
    ("admin-adapter-poses", "DELETE", B, None),
    ("admin-adapter-poses", "PUT", B, {"poses": []}),
    ("admin-adapter-watch-create", "POST", B, {}),
    ("admin-adapter-binding-create", "POST", D, {"target_type": "space", "external_ref": "x", "capabilities": ["events"]}),
    ("admin-adapter-config-versions", "POST", D, {"config": {"label": "x"}}),
    ("admin-adapter-webhook", "DELETE", D, None),
    ("admin-adapter-webhook", "PUT", D, {"url": "https://hooks.example.test/new"}),
    ("admin-adapter-webhook-rotate", "POST", D, {}),
    ("admin-device-detail", "PATCH", D, {"name": "n"}),
    ("admin-device-enrollment-create", "POST", D, {}),
    ("admin-device-revoke", "POST", D, {}),
    ("admin-adapter-credential-detail", "DELETE", {"pk": "foreign:credential"}, None),
    ("admin-adapter-watch-detail", "DELETE", {"pk": "foreign:watch"}, None),
    ("admin-adapter-watch-snapshot", "POST", {"pk": "foreign:watch"}, {}),
    ("admin-adapter-credentials", "POST", {"makerspace_id": FM}, {"kind": "pin", "label": "x", "secret": "739152"}),
    ("admin-adapter-type-profile", "PUT", {"makerspace_id": HOME, "machine_type_id": "foreign:mtype"}, {}),
    ("admin-device-list", "POST", {"makerspace_id": FM}, {"kind": "adapter", "name": "n"}),
]


def _side(slug):
    case = adapter_case(slug, caps=rw.CAPS, extra=("locate.calibrate", "locate.indicate"))
    w = SimpleNamespace(**case)
    w.actor = case["manager"]
    w.binding = AdapterBinding.objects.get(pk=case["binding_id"])
    w.member = plain_member(f"{slug}-owner", w.space)
    w.now = timezone.now()
    rw.hook(w)  # the rotate route needs a configured webhook on the control (home) device
    ids = {"binding": w.binding.pk, "device": w.device.pk, "mtype": w.machine.machine_type_id,
           "watch": rw.watch(w).pk, "credential": rw.credential(w).pk}
    return w, ids


@pytest.fixture
def sweep():
    home, home_ids = _side("sweep-dev-home")
    foreign, foreign_ids = _side("sweep-dev-foreign")
    tokens = {HOME: home.space.pk, FM: foreign.space.pk}
    for prefix, ids in (("home", home_ids), ("foreign", foreign_ids)):
        tokens.update({f"{prefix}:{k}": v for k, v in ids.items()})
    return home.client, tokens


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c[0]}-{c[1]}")
def test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_device_route(case, sweep):
    client, tokens = sweep
    name, method, spec, body = case
    prove_tenancy(client, "devices:" + name, method, spec, tokens, body)
