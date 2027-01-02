"""Fork parity for return workflows, stock attribution and return-only admission."""

from unittest.mock import Mock

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.boxes.models import Box, BoxScan, QrCode, QrScanEvent
from apps.hardware_requests.models import (
    HardwareRequest, PublicProblemReport, PublicToolLoan, RequesterAccountability, ReturnEvent,
)
from apps.inventory.models import InventoryAsset, TrackingMode
from tests.accounts.native_helpers_m1d import attested_login
from tests.fixed_roles.helpers import staff_account
from tests.handout_roles import make_handout_member
from tests.hardware_requests.test_mod1b_native_lending_parity import PASSWORD, bearer
from tests.return_helpers import authenticated_client, make_issue_evidence, make_return_evidence
from tests.test_admin_direct_loans import direct_payload, direct_url, make_admin, return_body
from tests.test_problem_report_triage import _payload, _returned_report, _triage_url
from tests.test_public_self_checkout import (
    checkout_payload, checkout_url, eligible_member, evidence_url, make_asset_qr, make_product,
    make_qr, make_space, member_client, return_payload, return_url,
)
from tests.test_serialized_handout import issue_request, make_asset, setup_individual_issue

pytestmark = pytest.mark.django_db


def check(response, status, code=None):
    assert response.status_code == status, response.data
    assert response.data.get("code") == code, response.data


def presign(monkeypatch):
    monkeypatch.setattr(
        "apps.hardware_requests.self_checkout_contact.presigned_upload",
        Mock(return_value={"url": "https://storage.test/upload", "fields": {}}),
    )
    return {"content_type": "image/png", "size_bytes": 4321, "evidence_type": "return"}


def self_checkout(space, borrower, qr, client=None):
    client = client or member_client(borrower)
    check(client.post(checkout_url(space), checkout_payload(space, borrower, qr.payload), format="json"), 201)
    return PublicToolLoan.objects.get(requester=borrower, qr_code=qr, status="checked_out")


def report_return(space, borrower, qr):
    client = member_client(borrower)
    reply = client.post(return_url(space), return_payload(
        space, borrower, qr.payload, report_problem=True, problem_note="Intermittent power",
    ), format="json")
    check(reply, 200)
    return PublicProblemReport.objects.get(requester=borrower, resolved_at__isnull=True)


def direct_issue(space, actor, borrower, **body):
    client = authenticated_client(actor)
    response = client.post(direct_url(space), direct_payload(
        makerspace=space, borrower=borrower, evidence_id=make_issue_evidence(space, actor).pk, **body,
    ), format="json")
    check(response, 201)
    return PublicToolLoan.objects.get(pk=response.data["id"])


def direct_return_url(loan):
    return reverse("hardware_requests:direct-loan-return", args=[loan.pk])


@pytest.mark.parametrize("tracking", [TrackingMode.QUANTITY, TrackingMode.INDIVIDUAL])
def test_problem_report_holds_stock_until_triage(tracking):
    space = make_space("quarantine")
    borrower = eligible_member(space)
    product = make_product(space, tracking_mode=tracking, total_quantity=1, available_quantity=1,
                           public_self_checkout_enabled=True)
    asset = None
    if tracking == TrackingMode.INDIVIDUAL:
        asset = make_asset(space, product)
        asset.public_self_checkout_enabled = True
        asset.save(update_fields=["public_self_checkout_enabled"])
    qr = make_asset_qr(space, asset) if asset else make_qr(space, product)
    self_checkout(space, borrower, qr)
    report = report_return(space, borrower, qr)
    product.refresh_from_db()
    item = report.request.items.get()
    assert (product.available_quantity, product.issued_quantity, product.needs_fix_quantity, item.quarantined_quantity) == (0, 0, 1, 1)
    if asset:
        asset.refresh_from_db()
        assert asset.status == InventoryAsset.Status.MAINTENANCE
    denied = member_client(borrower).post(checkout_url(space), checkout_payload(space, borrower, qr.payload), format="json")
    check(denied, 400, "tool_unavailable")

    editor = staff_account(space, "quarantine-editor", "inventory_manager")
    result = authenticated_client(editor).post(_triage_url(space, report), _payload("damaged", item), format="json")
    check(result, 200)
    product.refresh_from_db()
    item.refresh_from_db()
    report.request.refresh_from_db()
    assert (product.available_quantity, product.needs_fix_quantity, product.damaged_quantity) == (0, 0, 1)
    assert (item.quarantined_quantity, item.returned_quantity, item.damaged_quantity) == (0, 0, 1)
    assert report.request.status == HardwareRequest.Status.CLOSED_WITH_ISSUE
    assert AuditLog.objects.filter(action="request.closed_with_issue", target_id=str(report.request_id),
                                   meta__problem_report_id=report.pk).exists()
    if asset:
        asset.refresh_from_db()
        assert asset.status == InventoryAsset.Status.DAMAGED
        receipt = AuditLog.objects.get(action="problem_report.triaged", target_id=str(report.pk))
        assert receipt.meta["movements"][0]["assets"] == [{"asset_id": asset.pk, "before": "maintenance", "after": "damaged"}]
        assert AuditLog.objects.filter(action="asset.problem_report_triaged", target_id=str(asset.pk),
                                       meta__request_id=report.request_id).exists()


@pytest.mark.parametrize("operation", ["triage", "resolve"])
def test_reports_off_triage_attributes_stock_and_release_drains_only_its_report(operation):
    space = make_space("quarantine-two")
    space.enabled_modules = [module for module in space.enabled_modules if module != "reports"]
    space.save(update_fields=["enabled_modules"])
    editor = staff_account(space, "two-report-editor", "inventory_manager")
    product = make_product(space, total_quantity=3, available_quantity=3, public_self_checkout_enabled=True)
    qr = make_qr(space, product)
    borrowers = [eligible_member(space, username=f"borrower-{index}") for index in range(2)]
    reports = []
    for borrower in borrowers:
        self_checkout(space, borrower, qr)
        reports.append(report_return(space, borrower, qr))

    client = authenticated_client(editor)
    listing = client.get(f"/api/v1/admin/makerspace/{space.pk}/problem-reports")
    check(listing, 200)
    assert {row["id"] for row in listing.data["results"]} == {report.pk for report in reports}
    check(client.post(_triage_url(space, reports[0]), _payload("missing", reports[0].request.items.get()),
                      format="json"), 200)
    product.refresh_from_db()
    assert (product.available_quantity, product.needs_fix_quantity, product.lost_quantity) == (1, 1, 1)
    receipt = AuditLog.objects.get(action="problem_report.triaged", target_id=str(reports[0].pk))
    movement, = receipt.meta["movements"]
    assert movement["from_quarantine"] == 1
    assert movement["before"]["needs_fix_quantity"] == 2 and movement["after"]["needs_fix_quantity"] == 1

    if operation == "resolve":
        url = f"/api/v1/admin/makerspace/{space.id}/problem-reports/{reports[1].id}/resolve"
        check(client.post(url, format="json"), 200)
        check(client.post(url, format="json"), 200)
    else:
        check(client.post(_triage_url(space, reports[1]), {"outcome": "no_issue"}, format="json"), 200)
    product.refresh_from_db()
    assert (product.available_quantity, product.needs_fix_quantity, product.lost_quantity) == (2, 0, 1)
    assert reports[1].request.items.get().quarantined_quantity == 0


def test_triage_only_selected_box_line_and_releases_the_other_quarantined_line():
    space = make_space("quarantine-box")
    borrower = eligible_member(space)
    editor = staff_account(space, "box-triage-editor", "inventory_manager")
    box = Box.objects.create(makerspace=space, label="Loan box")
    broken, good = [make_product(space, name=name, box=box, total_quantity=1, available_quantity=1,
                                 public_self_checkout_enabled=True) for name in ("Drill", "Cable")]
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.BOX, target_id=box.pk)
    self_checkout(space, borrower, qr)
    report = report_return(space, borrower, qr)
    assert set(report.request.items.values_list("product_id", "quarantined_quantity")) == {
        (broken.pk, 1), (good.pk, 1),
    }
    item = report.request.items.get(product=broken)
    check(authenticated_client(editor).post(_triage_url(space, report), _payload("damaged", item), format="json"), 200)
    broken.refresh_from_db()
    good.refresh_from_db()
    assert (broken.available_quantity, broken.needs_fix_quantity, broken.damaged_quantity) == (0, 0, 1)
    assert (good.available_quantity, good.needs_fix_quantity, good.damaged_quantity) == (1, 0, 0)
    assert not report.request.items.filter(quarantined_quantity__gt=0).exists()


def test_old_report_blocks_conversion_without_debiting_healthy_stock():
    space = make_space("open-report-conversion")
    editor = staff_account(space, "conversion-editor", "inventory_manager")
    client = authenticated_client(editor)
    product = make_product(space)
    report, item = _returned_report(space, product, quarantined=False)
    url = reverse("admin-inventory-convert-tracking", args=[product.pk])
    preview = client.get(url)
    check(preview, 200)
    assert not preview.data["allowed"]
    assert [blocker["code"] for blocker in preview.data["blockers"]] == ["open_problem_report"]
    conversion = client.post(url, {"target": "individual"}, format="json")
    check(conversion, 409, "conversion_blocked")
    assert [blocker["code"] for blocker in conversion.data["blockers"]] == ["open_problem_report"]

    check(client.post(_triage_url(space, report), _payload("damaged", item), format="json"), 200)
    product.refresh_from_db()
    assert (product.available_quantity, product.damaged_quantity) == (2, 0)


@pytest.mark.parametrize("switch", ["inventory.self_checkout", "loans.enabled"])
def test_existing_self_checkout_and_direct_loans_drain_after_switch_off(switch, monkeypatch):
    space = make_space("return-drain")
    borrower = eligible_member(space)
    admin = make_admin(space)
    staff = authenticated_client(admin)
    member = member_client(borrower)
    qr = make_qr(space, make_product(space, public_self_checkout_enabled=True))
    self_checkout(space, borrower, qr)
    direct_product = make_product(space, name="Desk loan")
    direct = direct_issue(space, admin, borrower, items=[{"product_id": direct_product.pk, "quantity": 1}])
    space.enabled_features = [key for key in space.enabled_features if key != switch]
    space.save(update_fields=["enabled_features"])

    listing = staff.get(direct_url(space))
    check(listing, 200)
    assert [row["id"] for row in listing.data["results"]] == [direct.pk]
    history = member.get(f"/api/v1/member/makerspaces/{space.pk}/borrowing-history?period=current")
    check(history, 200)
    assert {row["source"] for row in history.data["results"]} == {"admin_direct", "public_self_checkout"}

    upload = presign(monkeypatch)
    check(member.post(evidence_url(space), upload, format="json"), 201)
    check(member.post(evidence_url(space), {**upload, "evidence_type": "issue"}, format="json"), 404, "feature_disabled")
    check(member.post(checkout_url(space), checkout_payload(space, borrower, qr.payload), format="json"), 404, "feature_disabled")
    check(staff.post(direct_url(space), {}, format="json"), 404, "feature_disabled")
    check(member.post(return_url(space), return_payload(space, borrower, qr.payload), format="json"), 200)
    check(staff.post(direct_return_url(direct), return_body(make_return_evidence(space, admin), loan=direct), format="json"), 200)
    check(staff.get(direct_url(space)), 404, "feature_disabled")
    check(member.post(evidence_url(space), upload, format="json"), 404, "feature_disabled")
    assert AuditLog.objects.filter(action="request.returned", target_id=str(direct.request_id)).exists()


def test_restricted_member_can_return_only_own_loans_and_suspended_cannot(settings, monkeypatch):
    settings.API_CLIENT_AUTH_REQUIRED = False
    space = make_space("restricted-return")
    borrower = eligible_member(space)
    borrower.set_password(PASSWORD)
    borrower.save(update_fields=["password"])
    login, _ = attested_login(APIClient(), borrower, settings, monkeypatch)
    check(login, 200)
    client = bearer(login.data["access"])
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}", HTTP_X_MAKERSPACE_ID=str(space.pk))
    other = eligible_member(space, username="other-borrower")
    other_qr = make_qr(space, make_product(space, name="Other tool", public_self_checkout_enabled=True))
    own_qr = make_qr(space, make_product(space, public_self_checkout_enabled=True))
    own = self_checkout(space, borrower, own_qr)
    self_checkout(space, other, other_qr)
    User.objects.filter(pk=borrower.pk).update(access_status=User.AccessStatus.RESTRICTED)

    history = f"/api/v1/member/makerspaces/{space.pk}/borrowing-history"
    current = client.get(f"{history}?period=current")
    check(current, 200)
    assert [row["id"] for row in current.data["results"]] == [own.request_id]
    check(client.get(history), 401, "account_restricted")
    upload = presign(monkeypatch)
    check(client.post(evidence_url(space), upload, format="json"), 201)
    check(client.post(evidence_url(space), {**upload, "evidence_type": "issue"}, format="json"), 401, "account_restricted")
    check(client.post(checkout_url(space), checkout_payload(space, borrower, own_qr.payload), format="json"),
          401, "account_restricted")
    check(client.post(return_url(space), return_payload(space, borrower, other_qr.payload), format="json"),
          403, "requester_blocked")
    body = return_payload(space, borrower, own_qr.payload)
    blank = client.post(return_url(space), {**body, "remark": ""}, format="json")
    check(blank, 400)
    assert blank.data["remark"][0].code == "blank"
    User.objects.filter(pk=borrower.pk).update(access_status=User.AccessStatus.SUSPENDED)
    check(client.post(return_url(space), body, format="json"), 401, "account_suspended")
    check(client.post(evidence_url(space), upload, format="json"), 401, "account_suspended")
    User.objects.filter(pk=borrower.pk).update(access_status=User.AccessStatus.RESTRICTED)
    check(client.post(return_url(space), body, format="json"), 200)


def test_contact_borrower_can_confirm_return_when_lending_is_off(monkeypatch):
    from tests.test_r1_contact_self_checkout import _code, _contact, _post, _space, _upload

    sent = []
    monkeypatch.setattr("apps.integrations.email.send_email_verification_otp",
                        lambda to, code: sent.append((to, code)) or True)
    presign(monkeypatch)
    space = _space("contact-return-drain")
    qr = make_qr(space, make_product(space, public_self_checkout_enabled=True))
    photo_id, grant = _upload(space, "issue", sent)
    check(_post(space, "tools/checkout", {
        "payload": qr.payload, "evidence_id": photo_id, "evidence_grant": grant,
        **_contact(email_code=_code(space, sent)),
    }), 201)
    space.enabled_features = [key for key in space.enabled_features if key != "loans.enabled"]
    space.save(update_fields=["enabled_features"])
    count = len(sent)
    other = _post(space, "requests/email-code", {"email": "another@example.test"})
    assert other.status_code == 202 and not other.data
    assert len(sent) == count
    return_id, return_grant = _upload(space, "return", sent)
    check(_post(space, "tools/return", {
        "payload": qr.payload, "evidence_id": return_id, "evidence_grant": return_grant,
        "remark": "Returned after the switch was turned off", **_contact(email_code=_code(space, sent)),
    }), 200)
    check(_post(space, "requests/email-code", {"email": "ada@example.test"}), 404, "feature_disabled")


def test_public_return_cannot_close_staff_handout():
    space = make_space("direct-desk-only")
    admin = make_admin(space)
    borrower = eligible_member(space)
    qr = make_qr(space, make_product(space))
    direct = direct_issue(space, admin, borrower, qr_payloads=[qr.payload])
    response = member_client(borrower).post(return_url(space), return_payload(space, borrower, qr.payload), format="json")
    check(response, 400, "validation_error")
    direct.refresh_from_db()
    assert direct.status == PublicToolLoan.Status.CHECKED_OUT
    assert not ReturnEvent.objects.filter(request=direct.request).exists()


@pytest.mark.parametrize("source", ["list", "manual", "camera"])
def test_reviewed_return_scans_only_verified_present_units_and_audits_every_outcome(source):
    space, actor, product, loan, evidence = setup_individual_issue("return-source", quantity=2)
    client = authenticated_client(actor)
    assets = [make_asset(space, product) for _ in range(2)]
    labels = [make_asset_qr(space, asset) for asset in assets]
    check(issue_request(client, loan, evidence, [label.payload for label in labels]), 200)
    outcome = {"asset_id": assets[0].pk, "outcome": "returned", "capture_source": source}
    body = {
        "evidence_id": make_return_evidence(space, actor).pk, "remark": "Returned to the desk",
        "box_code": loan.assigned_box.code, "capture_source": source,
        "resolutions": [{"item_id": loan.items.get().pk,
                         "assets": [outcome, {"asset_id": assets[1].pk, "outcome": "missing"}]}],
    }
    endpoint = reverse("hardware_requests:request-return", args=[loan.pk])
    if source != "list":
        outcome["qr_payload"] = labels[1].payload
        check(client.post(endpoint, body, format="json"), 400, "return_validation_error")
        outcome["qr_payload"] = labels[0].payload
    check(client.post(endpoint, body, format="json"), 200)
    actual = list(QrScanEvent.objects.filter(request=loan, context="return").values_list("qr_code_id", "capture_source"))
    assert actual == ([] if source == "list" else [(labels[0].pk, source)])
    # The matched box code is always box-scan evidence, stamped with how the units were captured.
    assert list(BoxScan.objects.filter(request=loan, context="return").values_list("capture_source", flat=True)) == [source]
    assert set(AuditLog.objects.filter(action__in=["asset.returned", "asset.lost"], meta__request_id=loan.pk)
               .values_list("action", "target_id")) == {("asset.returned", str(assets[0].pk)), ("asset.lost", str(assets[1].pk))}


@pytest.mark.parametrize("index", [0, 1])
def test_partial_direct_return_releases_only_resolved_hold_and_replays(index):
    space = make_space("partial-direct")
    actor = make_admin(space)
    client = authenticated_client(actor)
    borrower = eligible_member(space)
    product = make_product(space, tracking_mode=TrackingMode.INDIVIDUAL, total_quantity=2, available_quantity=2)
    assets = [make_asset(space, product) for _ in range(2)]
    labels = [make_asset_qr(space, asset) for asset in assets]
    loan = direct_issue(space, actor, borrower, qr_payloads=[label.payload for label in labels])
    item = loan.request.items.get()
    body = {"evidence_id": make_return_evidence(space, actor).pk, "notes": "One tool returned",
            "qr_payload": labels[index].payload, "capture_source": "camera", "allow_partial": True,
            "resolutions": [{"item_id": item.pk, "assets": [{"asset_id": assets[index].pk, "outcome": "returned"}]}]}
    endpoint = direct_return_url(loan)
    check(client.post(endpoint, body, format="json", HTTP_IDEMPOTENCY_KEY="partial"), 200)
    check(client.post(endpoint, body, format="json", HTTP_IDEMPOTENCY_KEY="partial"), 200)
    check(client.post(endpoint, {**body, "notes": "Different return"}, format="json", HTTP_IDEMPOTENCY_KEY="partial"),
          409, "invalid_transition")
    loan.refresh_from_db()
    loan.request.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT
    assert loan.request.status == HardwareRequest.Status.PARTIALLY_RETURNED
    assert loan.qr_code_id == labels[1 - index].pk and loan.qr_ids == [labels[1 - index].pk]
    assert loan.asset_ids == [assets[1 - index].pk]
    assert ReturnEvent.objects.filter(request=loan.request).count() == 1
    assert AuditLog.objects.filter(action="asset.returned", target_id=str(assets[index].pk),
                                   meta__request_id=loan.request_id).count() == 1
    direct_issue(space, actor, borrower, qr_payloads=[labels[index].payload])
    final = {**body, "evidence_id": make_return_evidence(space, actor).pk, "qr_payload": labels[1 - index].payload,
             "allow_partial": False, "resolutions": [{"item_id": item.pk, "assets": [
                 {"asset_id": assets[1 - index].pk, "outcome": "damaged"},
             ]}]}
    check(client.post(endpoint, final, format="json"), 200)
    assert AuditLog.objects.filter(action="asset.damaged", target_id=str(assets[1 - index].pk),
                                   meta__request_id=loan.request_id).exists()
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.RETURNED


def test_partial_counted_direct_loan_stays_out_until_the_last_unit_returns():
    space = make_space("partial-counted-direct")
    actor = make_admin(space)
    client = authenticated_client(actor)
    borrower = eligible_member(space)
    product = make_product(space, total_quantity=3, available_quantity=3)
    loan = direct_issue(space, actor, borrower, items=[{"product_id": product.pk, "quantity": 3}])
    item = loan.request.items.get()
    body = return_body(make_return_evidence(space, actor), resolutions=[{"item_id": item.pk, "returned": 2}])
    check(client.post(direct_return_url(loan), body, format="json"), 400, "return_validation_error")
    check(client.post(direct_return_url(loan), {**body, "allow_partial": True}, format="json"), 200)
    item.refresh_from_db()
    loan.refresh_from_db()
    assert item.returned_quantity == 2 and loan.status == PublicToolLoan.Status.CHECKED_OUT
    assert not RequesterAccountability.objects.filter(request=loan.request).exists()
    check(client.post(direct_return_url(loan), return_body(make_return_evidence(space, actor), loan=loan),
                      format="json"), 200)
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.RETURNED


def test_return_only_staff_can_list_active_loans_but_cannot_issue():
    space = make_space("return-only")
    other = make_space("return-other")
    borrower = eligible_member(space)
    admin = make_admin(space)
    desk = make_handout_member("return-only-desk", space)
    product = make_product(space)
    loan = direct_issue(space, admin, borrower, items=[{"product_id": product.pk, "quantity": 1}])
    space.roles.filter(slug="handover").update(granted_actions=[
        rbac.Action.RETURN_REQUEST, rbac.Action.VIEW_INVENTORY, rbac.Action.UPLOAD_EVIDENCE,
    ])
    assert rbac.can(desk, rbac.Action.RETURN_REQUEST, space.pk)
    assert not rbac.can(desk, rbac.Action.ISSUE_DIRECT_LOAN, space.pk)
    reviewed = HardwareRequest.objects.create(
        makerspace=space, requester=borrower, status=HardwareRequest.Status.ISSUED,
    )
    client = authenticated_client(desk)
    for prefix in ("admin", "guest-admin"):
        active = client.get(f"/api/v1/{prefix}/makerspace/{space.pk}/active-loans")
        check(active, 200)
        assert [row["id"] for row in active.data["results"]] == [reviewed.pk]
    check(client.get(f"/api/v1/admin/makerspace/{space.pk}/accepted-requests"), 403, "permission_denied")
    check(client.get(f"/api/v1/admin/makerspace/{space.pk}/request-history"), 403, "permission_denied")
    check(client.get(f"/api/v1/admin/makerspace/{other.pk}/active-loans"), 404, "not_found")
    listing = client.get(direct_url(space))
    check(listing, 200)
    assert [row["id"] for row in listing.data["results"]] == [loan.pk]
    check(client.post(direct_url(space), {}, format="json"), 403, "permission_denied")
    check(client.get(direct_url(other)), 404, "not_found")
