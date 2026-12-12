"""Additional behavioral certificates; unknown entries still fail the original four guards."""
import json
from collections import Counter
from pathlib import Path

from tests.census.adapters.d10_completion_routes import (
    INCIDENT_METHODS, INCIDENT_OWNER, QR_METHODS, QR_OWNER, family_routes,
)

# The still-open part of the unfinished D10 inventory, pinned so that only a NEW gap or a closed one fails.
OPEN_GAPS = json.loads(Path(__file__).with_name("open_gaps_census_D10.json").read_text(encoding="utf-8"))

ASSETS = "test_completion_assets_census_D10.py::test_asset_bucket_command_from_every_live_pair"
INCIDENTS = "test_completion_incidents_census_D10.py::test_incident_update_from_every_live_state"
INCIDENT_COMMANDS = "test_completion_incidents_census_D10.py::test_incident_other_commands_keep_exact_effects_in_every_state"
INCIDENT_LISTS = "test_completion_incident_lists_census_D10.py::test_incident_lists_empty_and_three_hundred"
DOCUMENT_EMAIL = "test_completion_document_email_census_D10.py::test_document_email_from_every_live_state_and_event"
QR_BATCHES = "test_completion_qr_census_D10.py::test_every_mounted_batch_command_from_every_live_state"
QR_GENERATE = "test_completion_qr_census_D10.py::test_generation_creates_the_missing_unit_and_reconciles_all_buckets"
QR_REVOKE = "test_completion_qr_census_D10.py::test_qr_revoke_from_every_live_state_has_exact_effects"
MACHINES = "test_completion_machines_census_D10.py::test_measured_status_command_from_every_live_pair"
WORK_ORDERS = "test_completion_work_orders_census_D10.py::test_work_order_move_from_every_live_pair"
WORK_ORDER_CREATE = "test_completion_work_orders_census_D10.py::test_work_order_creation_for_every_live_subject"
WORK_ORDER_ASSIGN = "test_completion_work_orders_census_D10.py::test_work_order_assignment_from_every_live_state"
WORK_ORDER_LIST = "test_completion_work_order_lists_census_D10.py::test_work_order_lists_empty_and_three_hundred"
WORK_ORDER_OWNER = "apps.maintenance.views_work_orders"
WORK_ORDER_METHODS = {("WorkOrderListView", "GET"), ("WorkOrderListView", "POST"),
                      ("WorkOrderMoveView", "POST"), ("WorkOrderAssignView", "POST")}

FIELD_CASES = {
    "apps.inventory.models.InventoryAsset.status": ASSETS,
    "apps.maintenance.incidents.models.Incident.status": INCIDENTS,
    "apps.integrations.models_document_email.DocumentEmailIntent.state": DOCUMENT_EMAIL,
    "apps.boxes.models.QrCode.status": QR_REVOKE,
    "apps.machines.models_catalog.Machine.status": MACHINES,
    "apps.maintenance.models_work_orders.WorkOrder.status": WORK_ORDERS,
}
WRITER_CASES = {
    "apps.inventory.availability_assets.move_asset_status": ASSETS,
    "apps.maintenance.incidents.services.update": INCIDENTS,
    "apps.maintenance.incidents.services._create": INCIDENT_COMMANDS,
    "apps.integrations.document_email_state.decide": DOCUMENT_EMAIL,
    "apps.boxes.services.revoke_qr_code": QR_REVOKE,
    "apps.operations.services_qr_assets._create_asset_qr": QR_GENERATE,
    "apps.operations.services_qr_assets.generate_assets_with_qr": QR_GENERATE,
    "apps.operations.views_qr_batches.QrPrintBatchListCreateView.create": QR_BATCHES,
    "apps.operations.views_qr_batches.AssetQrView.post": QR_BATCHES,
    "apps.machines.status_tracking.change_status": MACHINES,
    "apps.maintenance.work_orders.move": WORK_ORDERS,
    "apps.maintenance.work_orders.create_work_order": WORK_ORDER_CREATE,
}


def route_cases(method):
    """One certificate per complete mount. New family methods are never inferred covered."""
    cases = {}
    for owner, supported in ((QR_OWNER, QR_METHODS), (INCIDENT_OWNER, INCIDENT_METHODS),
                             (WORK_ORDER_OWNER, WORK_ORDER_METHODS)):
        for route in family_routes(owner):
            if (route.view_cls.__name__, route.method) not in supported or (
                    (route.method == "GET") != (method == "GET")):
                continue
            if owner == QR_OWNER:
                proof = QR_BATCHES
            elif owner == WORK_ORDER_OWNER:
                proof = {("WorkOrderListView", "GET"): WORK_ORDER_LIST,
                         ("WorkOrderListView", "POST"): WORK_ORDER_CREATE,
                         ("WorkOrderMoveView", "POST"): WORK_ORDERS,
                         ("WorkOrderAssignView", "POST"): WORK_ORDER_ASSIGN}[(route.view_cls.__name__, route.method)]
            elif route.view_cls.__name__ == "IncidentDetailView" and route.method == "PATCH":
                proof = INCIDENTS
            elif route.view_cls.__name__ in {"IncidentListView", "MemberIncidentView"} and route.method == "GET":
                proof = INCIDENT_LISTS
            else:
                proof = INCIDENT_COMMANDS
            assert route.key not in cases, ("duplicate mounted certificate", route.key)
            cases[route.key] = proof
    return cases


def assert_complete(universe, cases, reasons, *, label):
    """Keep every gap named and group its owner; counts never replace set equality."""
    from tests.census.discovery_census_D10 import assert_classified
    actual = set(universe)
    missing = sorted(actual - set(cases) - set(reasons))
    owners = Counter(universe[key] for key in missing)
    if missing:
        # Counts are printed before the unchanged exact guard's complete key list.
        print({"guard": label, "total": len(actual), "cases": len(set(cases) & actual),
               "reasons": len(set(reasons) & actual), "missing": len(missing),
               "missing_by_family": dict(sorted(owners.items()))})
    pinned = set(OPEN_GAPS[label])
    new, closed = sorted(set(missing) - pinned), sorted(pinned - set(missing))
    if new or closed:
        # The exact re-pin payload: copy this line's list into open_gaps_census_D10.json under the guard's label.
        print("D10_OPEN_GAPS_JSON", label, json.dumps(missing))
    assert not new and not closed, {"unclassified_new_gaps": new, "pinned_open_but_now_classified_or_gone": closed}
    assert_classified(actual, cases, {**reasons, **dict.fromkeys(pinned, "pinned open gap (open_gaps_census_D10.json)")})
