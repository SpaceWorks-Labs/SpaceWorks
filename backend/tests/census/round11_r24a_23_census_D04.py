"""Round 24A shard 23 (decisions 627, 760, 898): kiosk sign-in stamps the request clock.

``services_adapter_kiosk.start`` runs the credential decision at the request clock: the access-log ``created_at`` of a (denied) attempt is the clock instant (whole microsecond clock, no local-day rounding); every attempt is logged (L-A7).
"""
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22a_world_census_D04 import EDGE, adapter_world, freeze
from tests.census.scenarios_census_D04 import key


def kiosk_start(invoke, case, patch):
    from apps.devices.models import AdapterAccessLog
    world = adapter_world(case, caps=("status", "events", "checkout.kiosk"))
    space = world["space"]
    space.enabled_features = sorted(set(space.enabled_features or []) | {"inventory.self_checkout"})
    space.save(update_fields=["enabled_features"])
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        value = uuid4().hex  # an unknown credential: the attempt is denied but still logged (L-A7), whatever the workflow would say for a real member
        freeze(patch, at)
        try:
            invoke(world["principal"], {"binding_id": world["binding_id"], "credential": {"type": "nfc", "value": value}})
        except Exception:  # noqa: BLE001
            pass  # the workflow's own refusal is raised after the access log is written
        assert AdapterAccessLog.objects.filter(device=world["device"], created_at=at).exists(), (case.name, at)  # a decision log row carries exactly the request clock


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("devices.services_adapter_kiosk", "start", kiosk_start),))
DATABASE_CASES = set(CASES)
