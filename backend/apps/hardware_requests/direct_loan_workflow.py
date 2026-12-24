from apps.core.lock_order import lock_makerspace
from apps.accounts.account_kind_guards import require_member_account

from collections import Counter
from apps.makerspaces.local_time import add_local_days

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.hardware_requests.workflow_utils import lock_active_borrower
from apps.boxes.access import inventory_qr_codes
from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.boxes.qr_lookup import by_scanned_key, normalize_scanned, scanned_in_q
from apps.evidence.models import EvidencePhoto
from apps.evidence.consumption import mark_consumed
from apps.evidence.finalization import charge_storage_once, lock_evidence_for_attachment
from apps.hardware_requests import guest_lending
from apps.hardware_requests.box_checkout import container_subtree_ids
from apps.hardware_requests.handover_boxes import active_public_container_loan_exists, require_reviewed_box_free
from apps.hardware_requests.due_policy import effective_due
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.makerspaces.loan_policy import loan_days
from apps.hardware_requests.submission_idempotency import SubmissionKey
from apps.hardware_requests.direct_loan_audit import record_item_logs
from apps.hardware_requests.direct_loan_returns import return_direct_loan, validate_evidence_upload
from apps.hardware_requests.self_checkout_workflow import (
    _checkout_target,
    _issue_product,
    _issued_request,
    qr_has_active_loan,
)
from apps.hardware_requests.workflow_errors import InvalidTransition, RequestValidationError
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.inventory import availability
from apps.inventory.availability_stock import stock_changes
from apps.inventory.event_only import refuse_event_only
from apps.hardware_requests import kit_checklists as kits
from apps.hardware_requests.loan_eligibility import require_loan_eligible


def issue_direct_loan(
    makerspace,
    actor,
    *,
    borrower,
    evidence_id,
    remark,
    qr_payloads,
    items,
    container_id=None,
    kit_checklist=None,
    idempotency_key="",
):
    # The lapsed-term rule is about the BORROWER, not about who hands the tool over.
    require_member_account(borrower)
    require_loan_eligible(borrower, makerspace)  # decision 977: the borrower must satisfy "Who can use loans"
    # A fresh upload on retry does not change what staff intended to hand out.
    submission_key = SubmissionKey.parse(
        idempotency_key, actor=actor, operation="direct_handout",
        payload={"borrower_id": borrower.pk, "remark": remark, "qr_payloads": qr_payloads,
                 "items": items, "container_id": container_id, "kit_checklist": kit_checklist},
    )
    if submission_key is not None:
        prior = submission_key.replay(makerspace)
        if prior is not None:
            return prior.public_tool_loan
    # Decision 223: a member, or a non-member on a live guest pass whose borrowing mode allows it.
    # The desk is where presence and the waiver are enforced (planning is not).
    guest_lending.admit_borrower(makerspace, borrower)
    evidence = EvidencePhoto.objects.filter(
        pk=evidence_id,
        makerspace=makerspace,
        evidence_type=EvidencePhoto.EvidenceType.ISSUE,
    ).first()
    if evidence is None:
        raise RequestValidationError(gettext("Invalid issue evidence."), replay_code="evidence_invalid")
    if container_id is None and not qr_payloads and not items:
        raise RequestValidationError(gettext("Provide qr_payloads, items, or a container."))
    finalized = validate_evidence_upload(evidence, label="Issue")
    with transaction.atomic():
        from apps.tenant_migration.gate_runtime import assert_write_allowed
        assert_write_allowed(makerspace.pk)
        makerspace = lock_makerspace(makerspace.pk, role="write")
        if submission_key is not None:
            prior = submission_key.replay(makerspace)
            if prior is not None:
                return prior.public_tool_loan
        borrower = lock_active_borrower(makerspace, borrower)
        admitted = guest_lending.admit_borrower(makerspace, borrower)
        if not lock_evidence_for_attachment(evidence.pk):
            raise RequestValidationError(gettext("Evidence has expired under the retention policy."),
                                         replay_code="evidence_invalid")
        if HardwareRequest.objects.filter(issue_evidence=evidence).exists():
            raise RequestValidationError(gettext("Evidence already used."), replay_code="evidence_invalid")
        charge_storage_once(evidence, finalized.size)
        mark_consumed(evidence)
        container = None
        if container_id is not None:
            container = (
                Box.objects.select_for_update()
                .filter(pk=container_id, makerspace=makerspace)
                .first()
            )
            if container is None:
                raise RequestValidationError(gettext("Container is not in this makerspace."))
            if not container.is_active:
                raise RequestValidationError(gettext("Container is not active."))
            # A physical container can only be out on one active handout at a time.
            # Explicit check gives a clean 409; the partial-unique constraint is the
            # race backstop (mirrors the per-QR active-loan guard).
            require_reviewed_box_free(container, reveal_holder=False)
            if active_public_container_loan_exists(container):
                raise InvalidTransition(
                    gettext("That container is already out on another direct handout.")
                )

        # A container-only handout (no QRs, no items) assigns an EMPTY vessel. If the box
        # - OR any child box nested under it - still holds available contents, a
        # container-only loan would walk them out the door while leaving them logically
        # AVAILABLE (re-loanable) - so reject and make staff hand out the contents (scan
        # the box QR) or empty it first.
        if container is not None and not qr_payloads and not items:
            subtree_ids = container_subtree_ids(makerspace, container)
            has_contents = (
                InventoryProduct.objects.filter(
                    box_id__in=subtree_ids, is_archived=False, available_quantity__gt=0
                ).exists()
                or InventoryAsset.objects.filter(
                    box_id__in=subtree_ids, status=InventoryAsset.Status.AVAILABLE
                ).exists()
            )
            if has_contents:
                raise RequestValidationError(
                    gettext("Container is not empty. Scan the box QR to hand out its contents, "
                            "or empty the container before assigning it on its own.")
                )

        requester = borrower
        product_quantities = Counter()
        stock_before = {}
        asset_ids = []
        labels = []
        qrs = _locked_qrs_for_payloads(makerspace, qr_payloads)
        loan_container = container

        seen_qr_ids = set()
        for qr in qrs:
            if qr.id in seen_qr_ids:
                # Same physical QR scanned twice in one handout would decrement
                # stock twice for one item; reject before any mutation.
                raise InvalidTransition(gettext("The same QR code was scanned more than once."), replay_code="qr_mismatch")
            seen_qr_ids.add(qr.id)
            if qr.target_type == QrCode.TargetType.BOX and container is not None:
                if container.id != qr.target_id:
                    raise InvalidTransition(gettext("Scanned box does not match the selected container."),
                                            replay_code="qr_mismatch")
            if qr_has_active_loan(makerspace, qr):
                raise InvalidTransition(gettext("One scanned QR code is already checked out."))
            label, quantities, target_asset_ids, target_container = _checkout_target(
                qr, require_public=False, stock_before=stock_before,
            )
            if target_container is not None:
                if loan_container is None:
                    loan_container = target_container
                elif loan_container.id != target_container.id:
                    raise InvalidTransition(gettext("Only one handout container can be checked out at a time."))
            labels.append(label)
            product_quantities.update(quantities)
            asset_ids.extend(target_asset_ids)

        for item in items:
            product = _manual_product(makerspace, item["product_id"])
            quantity = item["quantity"]
            _issue_product(product, quantity, stock_before=stock_before)
            product_quantities[product] += quantity
            labels.append(product.name)

        require_loan_eligible(requester, makerspace, product_quantities)
        availability.enforce_product_borrow_limits(makerspace, requester, product_quantities)
        due_at = effective_due(makerspace, add_local_days(makerspace, timezone.now(), loan_days(makerspace, product_quantities)))
        due_at = guest_lending.cap_due(makerspace, requester, due_at)  # an on-site guest pass ends the loan
        request = _issued_request(
            makerspace,
            requester,
            requester.username,
            dict(product_quantities),
            requester_name=requester.display_name,
            contact_email=requester.email,
            contact_phone=requester.phone,
            return_due_at=due_at,
            requested_for="Admin direct handout",
            issued_by=actor,
        )
        if admitted.guest_pass is not None:
            guest_lending.require_deposit_possible(request, admitted.guest_pass)  # decision 223 (c)
        request.issue_evidence = evidence
        checklist = kits.record_issue(actor, request, loan_container, kit_checklist)
        request.issue_remark = kits.checklist_remark(str(remark or "").strip(), checklist)
        request.save(update_fields=["issue_evidence", "issue_remark", "updated_at"])
        if submission_key is not None:
            submission_key.record(request)
        audit.record(
            actor,
            "evidence.attached",
            makerspace=makerspace,
            target=request,
            meta={"evidence_id": evidence.id, "type": evidence.evidence_type, "stage": "issue",
                  "uploaded_by_id": evidence.uploaded_by_id},
        )
        try:
            with transaction.atomic():
                loan = PublicToolLoan.objects.create(
                    makerspace=makerspace,
                    qr_code=qrs[0] if qrs else None,
                    container=loan_container,
                    qr_ids=[qr.id for qr in qrs],
                    request=request,
                    requester=requester,
                    target_type="direct",
                    target_id=request.id,
                    target_label=", ".join(labels)[:200]
                    or (loan_container.label if loan_container else "Direct handout"),
                    asset_ids=asset_ids,
                    source=PublicToolLoan.Source.ADMIN_DIRECT,
                    due_at=due_at,
                )
        except IntegrityError as exc:
            raise InvalidTransition(
                gettext("That container is already out on another direct handout.")
            ) from exc
        for qr in qrs:
            QrScanEvent.objects.create(
                makerspace=makerspace,
                qr_code=qr,
                actor=actor,
                context=QrScanEvent.Context.ISSUE,
                request=request,
            )
        record_item_logs(
            actor, "admin_direct.checked_out", makerspace, request, loan,
            stock=stock_changes(makerspace.pk, stock_before),
        )
        # Lane L15 (A10): direct and kiosk handouts are charged like reviewed loans --
        # deposit (never blocking) and rental at checkout, after the handout commits.
        from apps.hardware_requests import loan_payments
        transaction.on_commit(lambda: loan_payments.on_request_issued(request.pk, actor))
        from .notification_loan_lifecycle import notify
        notify(loan, "issued", actor=actor)
        return loan


def _locked_qrs_for_payloads(makerspace, payloads):
    if not payloads:
        return []

    payloads = [normalize_scanned(payload) for payload in payloads]
    # Keyed by payload AND external label value, so a label printed outside SpaceWorks
    # hands out like a SpaceWorks one. Member-card QRs read as unknown payloads
    # (`boxes.access.inventory_qr_codes`).
    qrs_by_payload = by_scanned_key(
        inventory_qr_codes(QrCode.objects.select_for_update())
        .filter(
            scanned_in_q(payloads),
            makerspace=makerspace,
            status=QrCode.Status.ACTIVE,
        )
        .order_by("pk")
    )
    if any(payload not in qrs_by_payload for payload in payloads):
        raise RequestValidationError(gettext("QR code is not active for this makerspace."), replay_code="qr_revoked")
    return [qrs_by_payload[payload] for payload in payloads]


def _manual_product(makerspace, product_id):
    product = InventoryProduct.objects.select_for_update().filter(
        pk=product_id,
        makerspace=makerspace,
        is_archived=False,
    ).first()
    if product is None:
        raise RequestValidationError(
            gettext("Manual product is not in this makerspace or is archived.")
        )
    if product.tracking_mode == TrackingMode.INDIVIDUAL:
        raise RequestValidationError(
            gettext("Individual-tracked products require scanned asset QR codes for handout."), replay_code="qr_mismatch",
        )
    if product.is_consumable:
        raise RequestValidationError(gettext("Consumables are logged as used, not lent."))
    refuse_event_only([product])  # decision 221b
    return product
