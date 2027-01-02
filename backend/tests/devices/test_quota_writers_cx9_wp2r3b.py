"""Join real ORM creators and resolver operations to the three assigned quota cases (572)."""
import ast

from apps.makerspaces.limit_registry import ENFORCEMENT
from tests.devices.census_support_cx9_wp2r3b import ROUTES, reaches, writers

DESTINATIONS = {
    "adapter_snapshots": "apps.devices.services_adapter_commands.enqueue",
    "adapter_telemetry_points": "apps.devices.services_adapter_history._store",
    "shelf_checks_monthly": "apps.devices.services_shelf_check.record",
}
OPERATIONS = {key: {operation for operation in ROUTES if reaches(operation, destination)}
              for key, destination in DESTINATIONS.items()}
# Cases are expectations, not the census: a new path to a writer must fail this join until it has a case.
CASES = {
    "adapter_snapshots": {
        ("devices:admin-adapter-binding-command", "POST"): "generic_snapshot",
        ("devices:admin-adapter-watch-snapshot", "POST"): "watch_snapshot",
    },
    "adapter_telemetry_points": {
        ("devices:device-adapter-status", "POST"): "status",
        ("devices:device-adapter-events", "POST"): "sensor",
    },
    "shelf_checks_monthly": {("devices:admin-shelf-checks", "POST"): "shelf"},
}


def test_every_actual_quota_creator_route_has_a_behavioral_case():
    assert set(DESTINATIONS) <= set(ENFORCEMENT)
    assert OPERATIONS == {key: set(cases) for key, cases in CASES.items()}
    # Fail on a newly added key rather than silently applying the wrong counter/payload.
    assert set(OPERATIONS) == set(CASES)


def test_all_direct_model_creators_are_accounted_for_including_internal_non_admissions():
    observed = writers({"AdapterCommand", "AdapterTelemetryPoint", "ShelfCheck"})
    expected = {
        "apps.devices.services_adapter_commands.enqueue": ("AdapterCommand", None),
        "apps.devices.services_adapter_history._store": ("AdapterTelemetryPoint", None),
        "apps.devices.services_adapter_history._roll": ("AdapterTelemetryPoint", None),
        "apps.devices.services_shelf_check.record": ("ShelfCheck", None),
        "apps.devices.services_shelf_pointer._queue": ("AdapterCommand", "indicate"),
        "apps.devices.services_adapter_safety.queue_power_off": ("AdapterCommand", "power"),
        "apps.devices.services_adapter_label.notify_adapter": ("AdapterCommand", "print"),
        # Stops only (pause, power off, cancel_job) for starts an adapter fetched: never refused by a quota.
        "apps.devices.tagout_hold._queue_stop": ("AdapterCommand", None),
    }
    actual = {}
    for name, (model, call) in observed.items():
        command = next((kw.value for kw in call.keywords if kw.arg == "command"), None)
        actual[name] = (model, command.value if isinstance(command, ast.Constant) else None)
    assert actual == expected
    # _roll replaces raw rows with fewer aggregate rows. It is tested separately, never a new signed admission.
    assert set(DESTINATIONS.values()) == set(expected) - {
        "apps.devices.services_adapter_history._roll", "apps.devices.services_shelf_pointer._queue",
        "apps.devices.services_adapter_safety.queue_power_off", "apps.devices.services_adapter_label.notify_adapter",
        "apps.devices.tagout_hold._queue_stop"}
