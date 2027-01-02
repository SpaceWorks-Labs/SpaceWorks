"""Exact persisted effects, field footprints and audit attribution per round-5 command.

Expected values come from the controller contract and the owning workflow service
(request_workflow, request_lifecycle, handover_workflow, problem_report_workflow),
never from the response under test.
"""
from django.apps import apps

STOCK = {"available_quantity", "reserved_quantity", "updated_at"}
# owner -> {subject name -> fields that may change}. Every other column of every
# tracked row, and every bystander row, must be byte-identical afterwards.
ALLOWED = {
    "AcceptRequestView": {"request": {"status", "accepted_by_id", "accepted_at", "pickup_until", "updated_at"},
                          "item": {"accepted_quantity"}, "product_r5": STOCK},
    "RejectRequestView": {"request": {"status", "rejection_reason", "updated_at"}},
    "AssignBoxView": {"request": {"assigned_box_id", "updated_at"}},
    "StaffRequestCancelView": {"request": {"status", "closed_by_id", "closed_at", "updated_at"},
                               "product_r5": STOCK},
    "ProblemReportResolveView": {"report": {"outcome", "resolved_at", "resolved_by_id"}},
    "ProblemReportTriageView": {"report": {"outcome", "triage_note", "resolved_at", "resolved_by_id"}},
}
SUBJECTS = ("request", "item", "product_r5", "report", "bystander", "bystander_item", "bystander_product")
COUNTED = ("hardware_requests.HardwareRequest", "hardware_requests.HardwareRequestItem",
           "hardware_requests.PublicProblemReport", "boxes.BoxScan", "inventory.InventoryProduct")


def stored(case):
    """Whole rows of every tracked subject plus per-model row counts."""
    rows = {}
    for name in SUBJECTS:
        row = case.world.objects.get(name)
        if row is not None:
            rows[name] = type(row)._base_manager.filter(pk=row.pk).values().get()
    counts = {label: apps.get_model(label)._base_manager.count() for label in COUNTED}
    return rows, counts


def assert_footprint(case, before, after):
    allowed = ALLOWED[case.owner]
    assert before[0].keys() == after[0].keys()
    for name, old in before[0].items():
        changed = {field for field in old if old[field] != after[0][name][field]}
        assert changed <= allowed.get(name, set()), (case.owner, name, sorted(changed - allowed.get(name, set())))
    for name in set(allowed) & before[0].keys():
        assert before[0][name] != after[0][name], (case.owner, name, "Expected change did not persist")


def assert_effect(case, before, response):
    """Returns the exact ordered (action, target_type, target_id) audit attributions."""
    world, objects, owner = case.world, case.world.objects, case.owner
    data = response.data
    counts_before = before[1]
    counts = {label: apps.get_model(label)._base_manager.count() - counts_before[label] for label in COUNTED}
    request_model = apps.get_model("hardware_requests.HardwareRequest")
    if owner in {"ProblemReportResolveView", "ProblemReportTriageView"}:
        report = type(objects["report"]).objects.get(pk=objects["report"].pk)
        assert report.makerspace_id == world.space.pk
        assert (report.resolved_by_id, data["id"], data["resolved"]) == (world.actor.pk, report.pk, True)
        assert report.resolved_at is not None
        assert counts == dict.fromkeys(COUNTED, 0)
        if owner.endswith("TriageView"):
            assert (report.outcome, report.triage_note, data["outcome"]) == ("no_issue", case.body["note"], "no_issue")
        else:
            assert (report.outcome, report.triage_note) == ("no_issue", "")
        entries = [("problem_report.triaged", report._meta.label_lower, str(report.pk))]
        if owner.endswith("ResolveView"):
            entries.append(("public_problem.resolved", report._meta.label_lower, str(report.pk)))
        return entries
    row = request_model.objects.get(pk=objects["request"].pk)
    assert row.makerspace_id == world.space.pk
    assert (data["id"], data["status"]) == (row.pk, row.status)
    assert counts == {**dict.fromkeys(COUNTED, 0), **({"boxes.BoxScan": 1} if owner == "AssignBoxView" else {})}
    item = type(objects["item"]).objects.get(pk=objects["item"].pk)
    product = type(objects["product_r5"]).objects.get(pk=objects["product_r5"].pk)
    target = row._meta.label_lower
    if owner == "AcceptRequestView":
        assert (row.status, row.accepted_by_id) == ("accepted", world.actor.pk) and row.accepted_at is not None
        assert (item.requested_quantity, item.accepted_quantity) == (3, 2)
        assert (product.total_quantity, product.available_quantity, product.reserved_quantity) == (10, 8, 2)
        return [("request.accepted", target, str(row.pk))]
    if owner == "RejectRequestView":
        assert (row.status, row.rejection_reason) == ("rejected", case.body["reason"])
        assert (item.accepted_quantity, product.available_quantity, product.reserved_quantity) == (0, 10, 0)
        return [("request.rejected", target, str(row.pk))]
    if owner == "StaffRequestCancelView":
        assert (row.status, row.closed_by_id) == ("cancelled", world.actor.pk) and row.closed_at is not None
        # The accepted reservation (2 of 3) goes back to available through availability.
        assert (item.accepted_quantity, product.total_quantity, product.available_quantity,
                product.reserved_quantity) == (2, 10, 10, 0)
        return [("request.cancelled", target, str(row.pk)), ("loan.charge_checked", target, str(row.pk))]
    if owner == "AssignBoxView":
        box = objects["box"]
        assert (row.status, row.assigned_box_id) == ("accepted", box.pk)
        assert data["assigned_box_label"] == box.label
        scan = apps.get_model("boxes.BoxScan").objects.get(request=row)
        assert (scan.makerspace_id, scan.box_id, scan.actor_id, scan.context) == (
            world.space.pk, box.pk, world.actor.pk, "issue")
        return [("box.assigned", target, str(row.pk)), ("box.scanned", scan._meta.label_lower, str(scan.pk))]
    raise AssertionError((owner, "Missing persisted-effect oracle"))


def assert_audit_meta(case, entries):
    """Pin the structured meta the owning service records for each success."""
    owner, objects = case.owner, case.world.objects
    meta = {entry.action: entry.meta for entry in entries}
    if owner == "AcceptRequestView":
        assert {str(key): value for key, value in meta["request.accepted"]["accepted"].items()} == {
            str(objects["item"].pk): 2}
    elif owner == "StaffRequestCancelView":
        assert (meta["request.cancelled"]["from_status"], meta["request.cancelled"]["by_owner"],
                meta["request.cancelled"]["released_units"]) == ("accepted", False, 2)
        assert meta["loan.charge_checked"] == {
            "request_id": objects["request"].pk, "stage": "pickup_close", "subject_type": "loan_deposit",
        }
    elif owner == "AssignBoxView":
        assert meta["box.assigned"]["box_id"] == objects["box"].pk
    elif owner.startswith("ProblemReport"):
        assert meta["problem_report.triaged"]["outcome"] == "no_issue"
        assert meta["problem_report.triaged"]["loan_id"] == objects["report"].loan_id
        if owner.endswith("ResolveView"):
            assert meta["public_problem.resolved"] == {"loan_id": objects["report"].loan_id}
