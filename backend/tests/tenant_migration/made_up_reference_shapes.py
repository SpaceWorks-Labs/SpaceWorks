"""Rows the import reads closely: a number naming another row points at a real one, and a document whose
ids the import maps by their place has the shape the app writes. The export's own registries name the kinds.
"""
import json
from uuid import uuid4

from apps.payments.event_payouts.decision_snapshots import ELIGIBILITY_KEYS
from apps.tenant_migration.references import DISCRIMINATOR_REFERENCES
from apps.tenant_migration.tracking_references import COST_SOURCE_MODELS

from tests.tenant_migration.made_up_shapes import SHAPES, shape


def _declared(made, targets, first):
    """The first declared kind that has a row, trying `first` before the others; LookupError tries later."""
    for kind in (first, *targets):
        if targets[kind] in made:
            return kind, made[targets[kind]].pk
    raise LookupError(", ".join(sorted(set(targets.values()))))


def _target(label, first):
    def columns(made, _another):
        kind, pk = _declared(made, DISCRIMINATOR_REFERENCES[(label, "target_type", "target_id")], first)
        return {"target_type": kind, "target_id": pk}
    return columns


SHAPES["boxes.QrCode"] = _target("boxes.QrCode", "box")
SHAPES["operations.QrPrintBatchItem"] = _target("operations.QrPrintBatchItem", "box")


def _row(made, label):
    if label not in made:
        raise LookupError(label)
    return made[label]


@shape("hardware_requests.PublicToolLoan")
def _tool_loan(made, another):
    return {**_target("hardware_requests.PublicToolLoan", "product")(made, another),
            "asset_ids": [_row(made, "inventory.InventoryAsset").pk], "qr_ids": [_row(made, "boxes.QrCode").pk]}


@shape("machines.ConsumableCostRecord")
def _cost(made, _another):
    kind, pk = _declared(made, COST_SOURCE_MODELS, "pooled_service")
    return {"source_kind": kind, "source_id": pk}


@shape("events.EventFormRevision")
def _form(made, _another):
    # The stage form's own revision: assignments to that stage may only pin one of these.
    return {"form_key": "stage", "selector_kind": "stage", "selector_id": _row(made, "events.EventStageForm").pk}


@shape("events.EventResultRevision")
def _results(_made, _another):
    return {"aggregates": {}}


@shape("events.EventResultRound")
def _result_round(_made, _another):
    return {"calculation": {}}


@shape("events.GalleryConsentRevision")
def _gallery_choice(_made, _another):
    return {"selection": {}}


def _kit_lines(made):
    return [{"product_id": _row(made, "inventory.InventoryProduct").pk, "quantity_per_person": 1,
             "kind": "returnable"}]


for _label in ("inventory.EquipmentKitVersion", "inventory.EquipmentConsumablePlan",
               "inventory.EquipmentKitAllocation"):
    SHAPES[_label] = lambda made, _another: {"lines": _kit_lines(made)}


# A receipt holds a sealed, digested request. The one form that needs no digest of the source's ids is the
# receipt of an earlier move, which can no longer be replayed.
def _spent(snapshot):
    return {"imported_nonreplayable": True, "payload_sha256": "0" * 64, "intent_version": 2,
            "intent_snapshot": json.dumps(snapshot, sort_keys=True, separators=(",", ":"))}


@shape("inventory.EquipmentProposalReceipt")
def _proposal(made, _another):
    return {**_spent({"version": 2, "outcome_kind": "request", "unavailable": True}), "fingerprint_version": 2,
            "outcome_kind": "request", "request_id": _row(made, "hardware_requests.HardwareRequest").pk,
            "consumable_plan_id": None}


@shape("inventory.EquipmentConsumableUseReceipt")
def _use(made, _another):
    return {**_spent({"version": 2, "unavailable": True}),
            "plan_id": _row(made, "inventory.EquipmentConsumablePlan").pk, "allocation_id": None}


@shape("events.EventBookingDecision")
def _booking_decision(made, _another):
    return {"booking_id": _row(made, "bookings.Booking").pk, "creator_id": None, "operation_id": uuid4(),
            "generation": uuid4(), "revision": 1, "billing_owner": "booking", "intent_version": 1,
            "intent": {"version": 1, "unavailable": True}}


@shape("payments.PayoutEligibility")
def _eligibility(made, _another):
    return {"evidence": {**dict.fromkeys(ELIGIBILITY_KEYS),
                         "registration_id": _row(made, "events.EventRegistration").pk}}


@shape("payments.ReceiptAllocationOverride")
def _allocation(_made, _another):
    return {"allocation_snapshot": []}


@shape("events.EventPageRevision")
def _event_page_version(_made, _another):
    return {"schema_version": 1, "document": {"editorial_document": {}, "sections": [], "sessions": []}}


@shape("makerspaces.MakerspacePublicPageRevision")
def _space_page_version(_made, _another):
    return {"schema_version": 1, "document": {}}


@shape("events.EventPage")
def _event_page(made, _another):
    return {"event_id": _row(made, "events.Event").pk, "series_id": None, "venue": None}


# A move waits for an expiry or a cleanup that still runs: only a settled state travels.
@shape("evidence.EvidenceObjectRetentionState")
def _settled_photo(made, _another):
    return {"evidence_id": _row(made, "evidence.EvidencePhoto").pk, "status": "unusable",
            "object_expired_at": None, "claim_token": None, "claimed_at": None}


def point_pages_at_drafts(made):
    """A page that has saved versions names its draft, and an event page's draft is what the page holds now."""
    from apps.events.website_revisions import save_draft

    if revision := made.get("makerspaces.MakerspacePublicPageRevision"):
        type(revision.page).objects.filter(pk=revision.page_id).update(draft_revision=revision)
    if page := made.get("events.EventPage"):
        save_draft(type(page).objects.get(pk=page.pk))
