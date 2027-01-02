"""Writer-built hardware queues, loan commands and bulk import inputs."""
from datetime import timedelta

from tests.census.adapters.d07_sweep_batch02_rows import stage_evidence
from tests.census.adapters.d07_sweep_batch06_events import member


ACCEPT = ("request-accept", "POST")
ASSIGN = ("request-assign-box", "POST")
ISSUE = ("request-issue", "POST")
DUE = ("request-return-due", "POST")
ACCEPTED = ("accepted-requests", "GET")
ACTIVE = {("active-loans", "GET"), ("guest-admin-active-loans", "GET")}
HISTORY = ("request-history", "GET")
WAITLIST = ("staff-loan-waitlist", "GET")
DIRECT = ("direct-loans", "POST")
RETURN = ("direct-loan-return", "POST")
KIT = ("equipment-kit-list", "POST")
EVIDENCE = ("evidence-detail", "GET")
APPLY = ("inventory-import-apply", "POST")
JOB = ("inventory-import-jobs", "POST")
STORAGE = ACTIVE | {ISSUE, DIRECT, RETURN, EVIDENCE}
REQUESTS = ACTIVE | {ACCEPT, ASSIGN, ISSUE, DUE, ACCEPTED, HISTORY, WAITLIST}
CASES = REQUESTS | {DIRECT, RETURN, KIT, EVIDENCE, APPLY, JOB}
IMPORT_NAME = "D07 imported caliper"


def product_for(world):
    from apps.inventory.models import InventoryProduct

    return InventoryProduct.objects.create(makerspace=world.space, name="D07 loan caliper", is_public=True,
                                           total_quantity=1, available_quantity=1)


def request_control(case, world, store):
    # 1290 sweep: produce pending, accepted, issued and rejected requests through the actual handover writers; backend/apps/hardware_requests/request_workflow.py:74-162 and handover_workflow.py:37-145,217-248
    from django.utils import timezone
    from apps.evidence.models import EvidencePhoto
    from apps.hardware_requests import waitlist, workflow
    from apps.hardware_requests.request_workflow import RequesterSnapshot
    from tests.return_helpers import check_in_borrower, make_box

    product, borrower = product_for(world), member(world, "loan")
    row = workflow.submit_request(world.space, [{"product": product, "quantity": 1}],
        requester_principal=borrower, audit_actor=borrower,
        contact_snapshot=RequesterSnapshot(borrower.username, borrower.display_name, borrower.email, borrower.phone))
    bindings = {"pk": row.pk}
    if case == ACCEPT:
        return bindings, {"accepted_quantities": [{"item_id": row.items.get().pk, "quantity": 1}]}, row
    if case == HISTORY:
        row = workflow.reject_request(world.actor, row, "D07 reviewed request")
        return {}, None, row
    row = workflow.accept_request(world.actor, row)
    if case == ACCEPTED:
        return {}, None, row
    if case == WAITLIST:
        # 1290 sweep: exhaust the available unit through a reservation before another member joins; backend/apps/hardware_requests/waitlist.py:56-73 and loan_depth_views.py:173-185
        waiting = waitlist.join(member(world, "waitlist"), product, 1)
        return {}, None, waiting
    if case == DUE:
        due = (timezone.now() + timedelta(days=3)).replace(microsecond=0)
        return bindings, {"return_due_at": due.isoformat()}, (row, due)
    box = make_box(world.space)
    if case == ASSIGN:
        return bindings, {"box_code": box.code}, (row, box)
    row = workflow.assign_box(world.actor, row, box.code)
    check_in_borrower(world.space, borrower)
    photo = stage_evidence(world, store, EvidencePhoto.EvidenceType.ISSUE)
    if case == ISSUE:
        return bindings, {"evidence_id": photo.pk, "remark": "D07 reviewed handover"}, (row, photo)
    return {}, None, workflow.issue_request(world.actor, row, photo.pk)


def direct_control(case, world, store):
    # 1290 sweep: use a local active borrower and staged evidence, then return a specifically issued admin-direct loan; backend/apps/hardware_requests/direct_loan_views.py:96-153,253-272 and direct_loan_returns.py:76-109
    from apps.evidence.models import EvidencePhoto
    from apps.hardware_requests.direct_loan_workflow import issue_direct_loan
    from apps.makerspaces.platform import module_enabled
    from apps.presence.services import staff_check_in

    product, borrower = product_for(world), member(world, "direct-loan")
    # 1290 sweep: check the borrower in on deployments that require an open presence session; backend/apps/presence/guard.py:133-149
    if module_enabled(world.space, "presence"):
        staff_check_in(world.actor, borrower, world.space, 60)
    photo = stage_evidence(world, store, EvidencePhoto.EvidenceType.ISSUE)
    items = [{"product_id": product.pk, "quantity": 1}]
    if case == DIRECT:
        return {}, {"borrower_id": borrower.pk, "evidence_id": photo.pk, "items": items}, (product, photo)
    loan = issue_direct_loan(world.space, world.actor, borrower=borrower, evidence_id=photo.pk,
                            remark="D07 reviewed issue", qr_payloads=[], items=items)
    photo = stage_evidence(world, store, EvidencePhoto.EvidenceType.RETURN)
    return {"pk": loan.pk}, {"evidence_id": photo.pk, "notes": "D07 reviewed return",
                            "resolutions": [{"item_id": loan.request.items.get().pk, "returned": 1}]}, (loan, photo)


def control(case, world, store):
    if case in REQUESTS:
        return request_control(case, world, store)
    if case in {DIRECT, RETURN}:
        return direct_control(case, world, store)
    if case == EVIDENCE:
        # 1290 sweep: stage an uploaded photo and let the read resolve the staging fallback; backend/apps/evidence/views.py:162-200
        from apps.evidence.models import EvidencePhoto

        photo = stage_evidence(world, store, EvidencePhoto.EvidenceType.ISSUE)
        return {"pk": photo.pk}, None, photo
    if case == KIT:
        # 1290 sweep: use a returnable product and the exact canonical kit-line shape; backend/apps/inventory/equipment_kit_validation.py:6-29
        product = product_for(world)
        lines = [{"product_id": product.pk, "quantity_per_person": 1, "kind": "returnable"}]
        return {}, {"name": "D07 caliper kit", "lines": lines}, lines
    # 1290 sweep: use the documented structured rows input for synchronous apply and the queued import; backend/apps/admin_api/views_bulk.py:91-141
    body = {"rows": [{"name": IMPORT_NAME, "total_quantity": 1, "available_quantity": 1}]}
    if case == JOB:
        body["mode"] = "preview"
    return {}, body, None


def query_for(case, witness):
    # 1290 sweep: select the fixture within the already-scoped queue so other controls' rows do not affect it; backend/apps/admin_api/list_options.py:26-35 and backend/apps/hardware_requests/loan_depth_views.py:178-185
    if case in ACTIVE | {ACCEPTED, HISTORY}:
        return {"id": witness.pk}
    if case == WAITLIST:
        return {"product": witness.product_id}
    return None


def assert_control(case, data, witness):
    # 1290 sweep: assert the addressed queue row or changed request, evidence and counts; backend/apps/hardware_requests/queue_views.py:105-192 and direct_loan_views.py:96-153
    if case in ACTIVE | {ACCEPTED, HISTORY}:
        assert [(row["id"], row["status"]) for row in data["results"]] == [(witness.pk, witness.status)]
    elif case == WAITLIST:
        assert [(row["id"], row["status"], row["quantity"]) for row in data] == [(witness.pk, "waiting", 1)]
    elif case == ACCEPT:
        assert (data["id"], data["status"]) == (witness.pk, "accepted")
        assert [item["accepted_quantity"] for item in data["items"]] == [1]
    elif case == ASSIGN:
        row, box = witness
        assert (data["id"], data["status"], data["assigned_box_label"]) == (row.pk, "accepted", box.label)
    elif case == ISSUE:
        row, photo = witness
        assert (data["id"], data["status"], data["issue_evidence_id"]) == (row.pk, "issued", photo.pk)
    elif case == DUE:
        from django.utils.dateparse import parse_datetime

        row, due = witness
        assert (data["id"], data["status"], parse_datetime(data["return_due_at"])) == (row.pk, row.status, due)
    elif case == DIRECT:
        product, photo = witness
        assert (data["source"], data["status"], data["issue_evidence_id"], data["items"]) == (
            "admin_direct", "checked_out", photo.pk, [{"product_name": product.name, "quantity": 1}])
    elif case == RETURN:
        loan, photo = witness
        assert (data["id"], data["status"], data["return_evidence_id"], data["return_items"]) == (
            loan.pk, "returned", photo.pk, [])
    elif case == EVIDENCE:
        from django.conf import settings
        from apps.evidence.storage import staging_key

        ttl = settings.EVIDENCE_URL_TTL_SECONDS
        assert data == {"url": f"https://signed.example/{staging_key(witness.object_key)}?ttl={ttl}", "expires_in": ttl}
    elif case == KIT:
        assert data["id"] > 0 and (data["name"], data["revision"], data["current_version"], data["lines"]) == (
            "D07 caliper kit", 1, 1, witness)
    elif case == JOB:
        assert data["id"] > 0 and (data["mode"], data["status"], data["processed_rows"]) == ("preview", "pending", 0)
    else:
        row, = data["rows"]
        assert (data["valid"], data["applied"], data["created"], row["action"], row["data"]["name"]) == (
            True, True, 1, "create", IMPORT_NAME)
