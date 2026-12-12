"""D07 inventory programme: the open items of the six inventory obligations, as data.

Mirrors the assertions of `test_inventory_census_D07.py` exactly (same sets, same operators) so a count
here is the count that guard reports. Nothing in this module discharges an item; it only names them and
the facts a generator needs to decide whether a mechanical probe is honest.
"""
from functools import lru_cache

from tests.census.inventory_census_D07 import PARAM, operations, source_inventory, staff


def app_of(op):
    """The owning backend app of a route: the callback's module, `apps.<app>`."""
    import inspect
    module = (op.cls.__module__ if op.cls is not None else inspect.unwrap(op.callback).__module__) or ""
    parts = module.split(".")
    return parts[1] if len(parts) > 1 and parts[0] == "apps" else parts[0]


def route_kind(op):
    """`control` (Django admin mount), `drf` (APIView/ViewSet) or `func` (function/TemplateView callback)."""
    from config.control_plane_access import is_control_path
    if is_control_path(op.path):
        return "control"
    return "drf" if getattr(op.callback, "cls", None) is not None else "func"


def surface(op):
    from apps.accounts.delegated_routes import route_class
    return route_class(op.bare_name) or "unclassified"


def permission_names(op):
    cls = op.cls
    return tuple(sorted(getattr(p, "__name__", str(p)) for p in getattr(cls, "permission_classes", ()))) if cls else ()


@lru_cache(maxsize=1)
def covered_sets():
    """The five 'covered' unions the guards subtract, built exactly as the guards build them."""
    from tests.census.adapters.d07_protocols import protocol_keys
    from tests.census.test_generated_objects_census_D07 import GENERATED_PATH_CASES
    from tests.census.test_objects_census_D07 import OBJECT_HTTP_CASES
    from tests.census.test_related_census_D07 import ROLE_HTTP_CASES
    from tests.census.test_tenancy_census_D07 import candidates
    tenant = {(op.key, location, key) for op, location, key in candidates()}
    return {"tenant": tenant, "tenant_rows": tuple(candidates()), "object": set(OBJECT_HTTP_CASES), "generated": set(GENERATED_PATH_CASES),
            "role": set(ROLE_HTTP_CASES), "protocol": set(protocol_keys())}


def open_path_slots():
    """Obligation 1: (op, converter, name) path slots with no actual-foreign-object case."""
    sets = covered_sets()
    covered = {(op.key, "pk" if "<int:pk>" in op.path else "product_pk")
               for op in operations() if op.key in sets["object"]}
    covered |= {(op.key, name) for op, location, _key in sets["tenant_rows"] if location == "path"
                for _converter, name in PARAM.findall(op.path) if name in {"makerspace_id", "makerspace_pk"}}
    covered |= sets["generated"]
    return [(op, converter, name) for op in operations() for converter, name in PARAM.findall(op.path)
            if (op.key, name) not in covered]


def merged_lane_keys():
    from tests.census.inv_lanes_D07 import merged_set
    return merged_set("OPERATION_KEYS")


def open_operations(*, tier_b=True):
    """Obligation 5: operations (incl. non-API) with no protocol adapter (the guard's exact union, pins included).

    `tier_b=False` leaves the anonymous admission-gate adapter out, i.e. the count if the owner rejects tier B."""
    from tests.census.inv_pins_D07 import operation_keys, public_gate_keys
    sets = covered_sets()
    tenant_keys = {item[0] for item in sets["tenant"]}
    covered = (tenant_keys | sets["object"] | sets["role"] | {key for key, _s in sets["generated"]} | sets["protocol"]
               | operation_keys() | merged_lane_keys() | (public_gate_keys() if tier_b else set()))
    return [op for op in operations(api_only=False) if op.key not in covered]


def open_tenantless_staff():
    """Obligation 6: staff operations with no tenant, object or generated case."""
    from tests.census.inv_pins_D07 import keys_of
    sets = covered_sets()
    tenant_keys = {item[0] for item in sets["tenant"]}
    return [op for op in operations() if staff(op)
            if op.key not in tenant_keys | sets["object"] | {key for key, _s in sets["generated"]} | keys_of("tenantless") | merged_lane_keys()]


def open_related_declarations():
    from tests.census.test_related_census_D07 import bound_related_declarations
    inventory = source_inventory()
    declarations = set(inventory["related_fields"]) - set(inventory["readonly_related"])
    return sorted(declarations - bound_related_declarations())


def open_scalar_reads():
    from tests.census.test_inventory_census_D07 import SOURCE_INPUT_EXEMPTIONS, SOURCE_INPUT_HTTP_CASES
    discovered = set(source_inventory()["input_id_reads"])
    return sorted(discovered - set(SOURCE_INPUT_HTTP_CASES) - set(SOURCE_INPUT_EXEMPTIONS))


def open_serializer_relations():
    from tests.census.serializers_census_D07 import bound_runtime_relations, runtime_relations
    relations, errors = runtime_relations()
    return sorted(relations - bound_runtime_relations()), errors
