"""Subject builders for D07 area lane A: payments, shop, procurement, warranty (decision 1066).

Same pattern as `d07_subject_builders_r13`: a builder `fn(operation, world) -> path bindings` returns `{}` for a route that is
not its family. Every row is made by the writer production uses (`ledger_api`, `create_payment`, `reconcile_payments`,
`record_offline_refund`, `offline_claims.submit_claim`, `warranty.services`), never by an ORM insert of a money or state field.
`from_objects` copies the world's row dict for every prepare, so a builder is get-or-create against the database (the module world
outlives every request), keyed by a marker no other fixture uses.
"""
from datetime import timedelta
from decimal import Decimal

LEDGER_ROUTES = frozenset({"finance-entry", "finance-entry-void", "finance-entry-receipt"})
SETTLED_ROUTES = frozenset({"payment-settlement-amend", "payment-reconciliation-refund-offline",
                            "payment-deposit-release", "payment-refund-amend"})
ONLINE_ROUTES = frozenset({"payment-reconciliation-refund"})
CASE_ROUTES = frozenset({"refund-case-approve", "refund-case-decline", "refund-case-detail",
                         "admin-bulk-refund-cases", "admin-refund-case-membership-suggestion"})
# 1290 sweep: share the account-less charge raised by separate staff across both pay-link views; backend/apps/payments/pay_links.py:47-73
PAY_LINK_ROUTES = frozenset({"payment-area-pay-link", "payment-pay-link"})
PENDING_ROUTES = frozenset({"payment-reconciliation-mark-offline", "payment-reconciliation-waive",
                            "payment-area-reminder", "payment-reconciliation-bulk-mark-offline",
                            "payment-reconciliation-bulk-waive"})
CLAIM_ROUTES = frozenset({"payment-area-claim-confirm", "payment-area-claim-reject"})
TOBUY_HARDWARE = frozenset({"to-buy-mark-bought", "to-buy-move-to-inventory",
                            "to-buy-receipt-list", "to-buy-receipt-presign"})
TOBUY_PRINTING = frozenset({"to-buy-move-to-printing"})
TOBUY_RECEIPT = frozenset({"to-buy-receipt-detail", "to-buy-receipt-url"})
WARRANTY_HOST = frozenset({"admin-warranty-documents", "admin-warranty-document-presign"})
WARRANTY_DOC = frozenset({"admin-warranty-document-detail", "admin-warranty-document-url"})
DOCUMENT_ROUTES = frozenset({"staff-payment-document-url"})
PRICING_ITEM = frozenset({"pricing-override"})
MARKER = "d07-r14a"
PDF_BYTES = b"%PDF-1.4" + chr(10).encode() + b"%d07 census" + chr(10).encode()


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def world_payment(world):
    """The pending membership charge of the Space Manager's own membership (the census fixture row)."""
    from apps.payments.models import Payment
    row = world.objects.get("payments.Payment")
    return Payment.objects.get(pk=row.pk)


def ledger_entry(operation, world):
    """A live manual expense in the `inventory` domain, written by `ledger_api.record_expense` (a receipt photo for the url route)."""
    if operation.bare_name not in LEDGER_ROUTES:
        return {}
    from contextlib import nullcontext
    from apps.payments import ledger_api
    from apps.payments.models_ledger_entries import LedgerEntry
    with_receipt = operation.bare_name == "finance-entry-receipt"
    tag = MARKER + ("-receipt" if with_receipt else "-entry")
    entry = LedgerEntry.objects.filter(makerspace=world.space, description=tag, voided_at__isnull=True).first()
    if entry is None:
        with _admitted(world), (staged_receipt_patch() if with_receipt else nullcontext()):
            receipt = _receipt_photo(world) if with_receipt else None
            entry = ledger_api.record_expense(
                world.space, "inventory", None, Decimal("12.00"), "usd", "cash", "", receipt, "manual", "", world.actor,
                category="other_expense", description=tag)
    return {"entry_id": entry.pk}


def _receipt_photo(world):
    """A receipt EvidencePhoto from the real presign (`issue_upload`). No bytes are uploaded in the census world, so the finalize
    step that reads the object is answered by `staged_receipt_patch` for this one write; `ledger_api` still writes the entry."""
    from apps.evidence.services_upload import issue_upload
    photo, _data = issue_upload(world.space, actor=world.actor, evidence_type="receipt", content_type="image/png", size_bytes=100)
    return photo


def staged_receipt_patch():
    """Context manager: `storage.finalize_upload` reports the presigned upload as present (100 bytes, the announced type)."""
    from types import SimpleNamespace
    from unittest.mock import patch
    return patch("apps.evidence.storage.finalize_upload",
                 side_effect=lambda photo, *_args, **_kwargs: SimpleNamespace(size=100, content_type=photo.content_type or "image/png"))


def pending_payment(operation, world):
    if operation.bare_name not in PENDING_ROUTES:
        return {}
    return {"payment_id": world_payment(world).pk}


def accountless_payment(operation, world):
    """A pending gift raised by the Space Manager through `donations.services.create_gift` (a guest donor: account-less money,
    `Payment.ACCOUNTLESS_SUBJECT_TYPES`), the one charge a pay link may be made for."""
    if operation.bare_name not in PAY_LINK_ROUTES:
        return {}
    from apps.payments.donations.identity import Donor
    from apps.payments.donations.models_donations import Donation
    from apps.payments.donations.services import create_gift
    from apps.payments.models import Payment
    payment = Payment.objects.filter(makerspace=world.space, subject_type="donation", member__isnull=True,
                                     status=Payment.Status.PENDING).first()
    if payment is None:
        from apps.accounts.models import User
        from tests.fixed_roles.helpers import staff_account
        # `pay_links._raised_by_staff` reads the CREATOR's whole action set; the control actor's own set is a recorded one, so a
        # different staff member (an Inventory Manager of the space) raises the gift, as a desk colleague would.
        raiser = User.objects.filter(username="d07-r14a-raiser").first() or staff_account(world.space, "d07-r14a-raiser", "inventory_manager")
        with _admitted(world):
            _donation, payment = create_gift(
                world.space, Donor(account=None, name="D07 donor", email="d07-donor@example.com", actor=raiser),
                amount=Decimal("25.00"), source=Donation.Source.DESK, actor=raiser)
    return {"payment_id": payment.pk}


def online_payment(operation, world):
    """A loan-deposit charge captured online: `create_payment`, then `online_settlement.settle_capture` (the one writer the webhooks
    and the gateway poll share). The provider call of the refund is the matrix's explicit double (`matrix_external_doubles`)."""
    if operation.bare_name not in ONLINE_ROUTES:
        return {}
    from django.db import transaction
    from apps.hardware_requests.models import HardwareRequest
    from apps.payments import services as payment_services
    from apps.payments.models import Payment
    from apps.payments.online_settlement import settle_capture
    tag = MARKER + "-online"
    with _admitted(world):
        loan = HardwareRequest.objects.filter(makerspace=world.space, requester_username=tag).first()
        if loan is None:
            loan = HardwareRequest.objects.create(makerspace=world.space, requester=world.actor, requester_username=tag,
                                                  status=HardwareRequest.Status.RETURNED)
        payment = Payment.objects.filter(makerspace=world.space, subject_type="loan_deposit", subject_id=loan.pk).first()
        if payment is None:
            from unittest.mock import patch
            from apps.payments.resolution import PaymentSource
            source = PaymentSource("raw", "sk_test_d07", "whsec_d07", publishable_key="pk_test_d07")
            with patch("apps.payments.availability.online_payments_enabled", return_value=True), \
                    patch("apps.payments.services.resolve_payment_source", return_value=source):
                payment = payment_services.create_payment(  # the real writer, stamped with the stripe vendor like a rail-on space
                    makerspace=world.space, subject_type="loan_deposit", subject_id=loan.pk, member=world.actor,
                    amount=Decimal("100.00"), currency="usd", created_by=world.actor)
        if payment.status == Payment.Status.PENDING:
            with transaction.atomic():
                locked = Payment.objects.select_for_update(of=("self",)).select_related("makerspace").get(pk=payment.pk)
                settle_capture(locked, provider=Payment.Provider.STRIPE, capture_id="pi_d07", event_id="evt_d07",
                               minor=10000, currency="usd")
    return {"payment_id": payment.pk}


def refund_case(operation, world):
    """An open refund REQUEST on a settled booking charge: `create_payment` -> `apply_reconciliation` (offline receipt) ->
    `services_refund_cases.request_refund` by the payer (the Space Manager account). A booking charge is owned by `manage_bookings`
    (`reconciliation_authority.SUBJECT_ACTIONS`), so the Booking Manager is a real decider next to the Space Manager."""
    if operation.bare_name not in CASE_ROUTES:
        return {}
    from django.db import transaction
    from django.utils import timezone
    from apps.payments import services as payment_services
    from apps.payments.models import Payment, RefundCase
    from apps.payments.reconciliation import apply_reconciliation
    from apps.payments.services_refund_cases import request_refund
    booking = world.objects["bookings.Booking"]
    with _admitted(world):
        payment = Payment.objects.filter(makerspace=world.space, subject_type="booking", subject_id=booking.pk).first()
        if payment is None:
            payment = payment_services.create_payment(
                makerspace=world.space, subject_type="booking", subject_id=booking.pk, member=world.actor,
                amount=Decimal("40.00"), currency="usd", created_by=world.actor)
        if payment.status == Payment.Status.PENDING:
            with transaction.atomic():
                locked = Payment.objects.select_for_update(of=("self",)).select_related("makerspace").get(pk=payment.pk)
                apply_reconciliation(locked, world.actor, Payment.Status.PAID_OFFLINE,
                                     {"method": "cash", "reference": "d07", "received_at": timezone.now()})
        case = RefundCase.objects.filter(payment=payment, status__in=RefundCase.ACTIVE_STATUSES).first()
        if case is None:
            case = request_refund(Payment.objects.get(pk=payment.pk), member=world.actor, reason="d07 census")
    return {} if operation.bare_name == "admin-bulk-refund-cases" else {"case_id": case.pk}  # the batch route names no case in its path


def settled_payment(operation, world):
    """A paid-offline loan-deposit charge on a returned loan: `create_payment`, then `reconcile_payments` as the Space Manager."""
    if operation.bare_name not in SETTLED_ROUTES:
        return {}
    payment = _settled_deposit(world)
    bindings = {"payment_id": payment.pk}
    if operation.bare_name == "payment-refund-amend":
        from apps.payments.models import Refund
        refund = Refund.objects.filter(payment=payment, provider=Refund.Provider.MANUAL, amended_by__isnull=True).first()
        if refund is None:
            refund = _manual_refund(world, payment)
        bindings["refund_id"] = refund.pk
    return bindings


def _settled_deposit(world):
    from apps.hardware_requests.models import HardwareRequest
    from apps.payments import services as payment_services
    from apps.payments.models import Payment
    with _admitted(world):
        loan = HardwareRequest.objects.filter(makerspace=world.space, requester_username=MARKER).first()
        if loan is None:
            loan = HardwareRequest.objects.create(makerspace=world.space, requester=world.actor, requester_username=MARKER,
                                                  status=HardwareRequest.Status.RETURNED)
        payment = Payment.objects.filter(makerspace=world.space, subject_type="loan_deposit", subject_id=loan.pk).first()
        if payment is None:
            payment = payment_services.create_payment(
                makerspace=world.space, subject_type="loan_deposit", subject_id=loan.pk, member=world.actor,
                amount=Decimal("100.00"), currency="usd", created_by=world.actor)
        if payment.status == Payment.Status.PENDING:
            from django.db import transaction
            from django.utils import timezone
            from apps.payments.reconciliation import apply_reconciliation
            with transaction.atomic():  # the writer `maker_checker.confirm` uses, so a second checker is not needed
                locked = Payment.objects.select_for_update(of=("self",)).select_related("makerspace").get(pk=payment.pk)
                apply_reconciliation(locked, world.actor, Payment.Status.PAID_OFFLINE,
                                     {"method": "cash", "reference": "d07", "received_at": timezone.now()})
        return Payment.objects.get(pk=payment.pk)


def _manual_refund(world, payment):
    from django.utils import timezone
    from apps.payments.models import Refund
    from apps.payments.services_refunds_offline import record_offline_refund
    with _admitted(world):
        return record_offline_refund(payment, amount=Decimal("1.00"), reason="d07", actor=world.actor,
                                     receipt={"method": "cash", "reference": "d07", "refunded_at": timezone.now()})


def paid_claim(operation, world):
    """A submitted 'I paid' claim on the pending membership charge, from `offline_claims.submit_claim`."""
    if operation.bare_name not in CLAIM_ROUTES:
        return {}
    from datetime import date
    from uuid import uuid4
    from apps.payments import offline_claims
    from apps.payments.models import PaymentClaim
    payment = world_payment(world)
    claim = PaymentClaim.objects.filter(payment=payment, status__in=PaymentClaim.OPEN_STATUSES).first()
    if claim is None:
        with _admitted(world):
            claim = offline_claims.submit_claim(payment, claimant=world.actor, reference=("D07" + uuid4().hex[:12]).upper(),
                                                paid_on=date.today() - timedelta(days=1))
    return {"claim_id": claim.pk}


def payment_document(operation, world):
    """The bill `issue_bill` writes for the pending membership charge."""
    if operation.bare_name not in DOCUMENT_ROUTES:
        return {}
    from apps.payments.documents import issue_bill
    from apps.payments.models import PaymentDocument
    payment = world_payment(world)
    document = PaymentDocument.objects.filter(payment=payment).order_by("pk").first()
    if document is None:
        with _admitted(world):
            issue_bill(payment, actor=world.actor)
        document = PaymentDocument.objects.filter(payment=payment).order_by("pk").first()
    return {"document_id": document.pk}


def tobuy_item(operation, world):
    """A To-Buy row of the stream the route works on (`access.can_manage_kind`), in the world's machine type for printing."""
    name = operation.bare_name
    if name not in TOBUY_HARDWARE | TOBUY_PRINTING | TOBUY_RECEIPT:
        return {}
    from apps.machines.models import MachineType
    from apps.procurement.models import ToBuyItem, ToBuyReceipt
    printing = name in TOBUY_PRINTING
    received = name == "to-buy-move-to-inventory"  # `move_to_inventory` takes a RECEIVED item
    tag = MARKER + ("-printing" if printing else "-received" if received else "-hardware")
    item = ToBuyItem.objects.filter(makerspace=world.space, name=tag).first()
    if item is None:
        item = ToBuyItem.objects.create(
            makerspace=world.space, kind=ToBuyItem.Kind.PRINTING if printing else ToBuyItem.Kind.HARDWARE,
            status=ToBuyItem.Status.RECEIVED if (received or printing) else ToBuyItem.Status.REQUESTED,
            name=tag, quantity=1, created_by=world.actor,
            machine_type=MachineType.objects.filter(makerspace=world.space).order_by("pk").first() if printing else None)
    if name in TOBUY_RECEIPT or name == "to-buy-receipt-list":  # the list needs a row for its result witness
        receipt = ToBuyReceipt.objects.filter(to_buy_item=item).first() or ToBuyReceipt.objects.create(
            to_buy_item=item, object_key=f"procurement/{world.space.pk}/{MARKER}.png", uploaded_by=world.actor)
        return {"pk": receipt.pk if name in TOBUY_RECEIPT else item.pk}
    return {"pk": item.pk}


def warranty_document(operation, world):
    """A warranty on the world's asset from `upsert_warranty`; the document row for the document routes."""
    name = operation.bare_name
    if name not in WARRANTY_HOST | WARRANTY_DOC:
        return {}
    from apps.inventory.models import InventoryAsset
    from apps.warranty import services
    from apps.warranty.models import Warranty, WarrantyDocument
    asset = world.objects["inventory.InventoryAsset"]
    asset = InventoryAsset.objects.get(pk=asset.pk)
    warranty = Warranty.objects.filter(asset=asset).first()
    if warranty is None:
        with _admitted(world):
            warranty, _created = services.upsert_warranty(world.actor, data={}, asset=asset)
    if name == "admin-warranty-document-presign" or (name == "admin-warranty-documents" and operation.method == "POST"):
        return {"pk": warranty.pk}
    document = WarrantyDocument.objects.filter(warranty=warranty).first() or WarrantyDocument.objects.create(
        warranty=warranty, object_key=f"warranty/{world.space.pk}/{MARKER}.pdf", original_filename="d07.pdf",
        content_type="application/pdf", size_bytes=10, uploaded_by=world.actor)  # the list needs a row for its witness
    return {"pk": warranty.pk if name in WARRANTY_HOST else document.pk}


def pricing_item(operation, world):
    """`<target_type>/<target_id>` of the price override routes: the world's hardware product (`inventory_product`)."""
    if operation.bare_name not in PRICING_ITEM:
        return {}
    return {"target_type": "inventory_product", "target_id": world.objects["inventory.InventoryProduct"].pk}


def shop_settings(operation, world):
    """The space's shop settings row, written by `settings_service.update_settings` (the production writer).

    `ShopSettings.for_makerspace` hands back an UNSAVED row until the first save, so a GET would answer `updated_at: null`
    and the declared result witness (a timestamp) could not hold; the first write also stamps `updated_by`."""
    if operation.bare_name != "admin-shop-settings":
        return {}
    from apps.shop.models import ShopSettings
    from apps.shop.settings_service import update_settings
    if not ShopSettings.objects.filter(makerspace=world.space).exists():
        with _admitted(world):
            update_settings(world.space, ShopSettings.for_makerspace(world.space), {"pickup_note": MARKER}, actor=world.actor)
    return {}


BUILDERS = (ledger_entry, refund_case, pending_payment, accountless_payment, online_payment, settled_payment, paid_claim, payment_document, tobuy_item, warranty_document,
            pricing_item, shop_settings)

# Route constants (the domain a rate-card route addresses).
ROUTE_BINDINGS = {"pricing-default": {"domain": "loans"}, "pricing-impact": {"domain": "loans"},
                   "admin-bulk-refund-cases": {"decision": "decline"}}  # decline needs no per-case receipt


def route_bindings(operation, world):
    return dict(ROUTE_BINDINGS.get(operation.bare_name, {}))


BUILDERS = (*BUILDERS, route_bindings)


def facts_for(operation, world):
    """Body facts the sampler cannot derive (the complete input serializer still validates them)."""
    name = operation.bare_name
    if name == "finance-entries" and operation.method == "POST":
        return {"domain": "inventory"}
    if name in {"payment-reconciliation-bulk-mark-offline", "payment-reconciliation-bulk-waive"}:
        return {"ids": [world_payment(world).pk]}
    if name == "refund-case-approve":
        from django.utils import timezone
        return {"amount": "1.00", "note": "d07", "receipt": {"method": "cash", "reference": "d07", "refunded_at": timezone.now().isoformat()}}
    if name == "refund-case-decline":
        return {"note": "d07 census decline"}
    if name == "admin-bulk-refund-cases":
        from apps.payments.models import RefundCase
        refund_case(operation, world)  # facts are read before the state builders run: the case must exist now
        case = RefundCase.objects.filter(payment__makerspace=world.space, status__in=RefundCase.ACTIVE_STATUSES).first()
        return {"ids": [case.pk], "reason": "d07 census decline"}
    if name == "to-buy-move-to-printing":
        return {"target": "spool", "material": "PLA", "color": "white", "brand": "d07", "lot_code": "d07",
                "initial_weight_grams": "1000.00", "remaining_weight_grams": "1000.00", "is_active": True}
    if name == "pricing-override" and operation.method == "PUT":
        return {"component": "rental_per_loan", "mode": "free"}
    if name == "payment-reconciliation-refund":
        return {"amount": "1.00", "reason": "d07"}
    if name == "admin-shop-settings" and operation.method == "PATCH":
        return {"policy_text": "D07 shop policy"}
    if name == "admin-warranty-document-presign":
        return {"content_type": "application/pdf", "filename": "d07.pdf", "size": 1000}
    if name == "to-buy-receipt-presign":
        return {"content_type": "application/pdf", "filename": "d07.pdf", "size": 1000}
    if name == "admin-warranty-documents" and operation.method == "POST":
        return {"object_key": _stored_object(world, "warranty"), "original_filename": "d07.pdf"}
    if name == "to-buy-receipt-list" and operation.method == "POST":
        return {"object_key": _stored_object(world, "procurement")}
    return {}


def _stored_object(world, prefix):
    """The FINAL key of a document the space owns (`<prefix>/<space>/...`). The finalize step's object reads are answered by the
    matrix's explicit storage doubles (`matrix_external_doubles`: the census blocks real DNS, so MinIO is unreachable)."""
    return f"{prefix}/{world.space.pk}/{MARKER}-final.pdf"
