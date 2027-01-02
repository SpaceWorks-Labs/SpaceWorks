"""Join live resolver methods to reviewed builders without merging URL aliases."""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from apps.tenant_migration.http_tenant_registry import tenant_route
from tests.census.adapters.d02_family_hooks import hooks
from tests.census.adapters.d09_event_mounts import owns_event_mount
from tests.census.adapters.d09_mounts import ADMISSION, PENDING_PAYMENTS
from tests.census.inv_pins_D07 import keys_of
from tests.census.inv_probe_D07 import early, platform_only
from tests.census.inventory_census_D07 import operations
from tests.flows.guard_core import load_registry
from tests.flows.route_enum import WRITE_METHODS, http_routes, normalise
from tests.write_admission_census import known
from tests.write_admission_census.exclusions import EXCLUSIONS
from tests.write_admission_census.flow_builders import booking_cases, machine_cases


@dataclass(frozen=True)
class GeneratedCase:
    operation: object
    source: str
    family: str
    committed: bool
    example: dict | None = None


def api_mutations():
    routes = {key: facts for key, facts in http_routes().items()
              if key[1] in WRITE_METHODS and facts["route"].startswith("/api/")}
    slack_post = ("notification-slack-oauth", "POST")
    if slack_post in routes:
        # The signed browser return consumes the same challenge as POST.
        routes["notification-slack-oauth", "GET"] = routes[slack_post]
    return routes


@lru_cache(maxsize=1)
def openapi_operations():
    path = Path(__file__).resolve().parents[3] / "frontend" / "openapi-schema.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    return {(re.sub(r"\{(\w+)\}", r"<\1>", path).rstrip("/"), method.upper()): operation
            for path, methods in document["paths"].items() for method, operation in methods.items()
            if method.upper() in WRITE_METHODS}


def request_example(info):
    content = info.get("requestBody", {}).get("content", {}).get("application/json", {})
    examples = [content.get("example"), *(example.get("value") for example in content.get("examples", {}).values())]
    # Examples supply literal command fields. The D07 factory supplies local
    # identities from the seeded rows, never the illustrative IDs in the schema.
    for example in examples:
        if isinstance(example, dict) and example:
            return example
    return None


# The command prepares the tenant's data key before its transaction, which a rollback-isolated case cannot give it.
PREPARES_KEYS = {"event-equipment-plan"}


@lru_cache(maxsize=1)
def generated_cases():
    from tests.census.inv_lane_c_05_D07 import NATIVE_ONLY
    from tests.census.test_role_matrix_census_D07 import ROLE_MATRIX_CASES, needs_committed_matrix, superadmin_only

    mounted = {(normalise(op.path), op.name, op.method): op for op in operations()}
    edit_flows, families, _duplicates = load_registry(raw=True)
    built_slots = keys_of("slots")

    cases = {}
    for key, facts in api_mutations().items():
        if key in known.CASES or key in EXCLUSIONS:
            continue
        op = mounted.get((facts["route"], facts["name"], key[1]))
        if op is None or getattr(op.callback, "cls", None) is None or superadmin_only(op):
            continue
        scope = tenant_route(op.path.lstrip("/"), op.name, op.method)
        if scope is None or not scope.tenant_scoped or scope.resolver == "device_header":
            continue
        family = families.get(key, facts["module"].split(".")[1])
        flow_key = op.bare_name, op.method
        if flow_key in booking_cases():
            cases[key] = GeneratedCase(op, "booking flow", family, False)
        elif flow_key in machine_cases():
            cases[key] = GeneratedCase(op, "member machine flow", family, False)
        elif op.key in ROLE_MATRIX_CASES:
            cases[key] = GeneratedCase(op, "D07 role matrix", family,
                                       needs_committed_matrix(op) or op.bare_name in PREPARES_KEYS)
        elif (op.key in built_slots and op.bare_name not in NATIVE_ONLY and not needs_committed_matrix(op)
              and not early(op) and not platform_only(op) and scope.resolver not in {"path_token", "bootstrap"}):
            cases[key] = GeneratedCase(op, "D07 object fixture", family, False)
        elif any(op.path.startswith(prefix) for prefix in hooks()):
            cases[key] = GeneratedCase(op, "D02 family", family, True)
        elif owns_event_mount(op) or op.bare_name in ADMISSION | PENDING_PAYMENTS:
            cases[key] = GeneratedCase(op, "D09 mount", family, True)
        elif key in edit_flows and scope.resolver in {"id", "slug", "object", "origin"}:
            info = openapi_operations().get((facts["route"].rstrip("/"), op.method), {})
            if (example := request_example(info)) is not None:
                cases[key] = GeneratedCase(op, "OpenAPI example", family, False, example)
    return cases
