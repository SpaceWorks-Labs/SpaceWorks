"""Local finance references embedded in source keys and refund policy snapshots."""

from django.apps import apps

from .audit_references import SOURCE_ID_PREFIX
from .insertion_errors import PrimaryKeyMapUnavailable


LEDGER_SOURCE_MODELS = {
    "maintenance.log": "maintenance.MaintenanceLog",
    "maintenance.subject_log": "maintenance.SubjectMaintenanceLog",
    "procurement.to_buy": "procurement.ToBuyItem",
    "repairs.payout": "maintenance.IssueReport",
}
REFUND_SHARE_ITEM_MODELS = {
    "booking": "bookings.Booking",
    "registration": "events.EventRegistration",
    "machine_job": "machines.MachineServiceRequest",
    "membership_charge": "payments.Payment",
}
REFUND_SHARE_FACT_MODELS = {
    "booking_id": "bookings.Booking",
    "registration_id": "events.EventRegistration",
    "service_request_id": "machines.MachineServiceRequest",
    "plan_id": "makerspaces.MembershipPlan",
    "term_id": "makerspaces.MembershipTerm",
    "refund_id": "payments.Refund",  # a failed refund's share names it; never another space's refund
}


def _historical_pk(pk_map, label, source_pk):
    if str(source_pk).startswith(SOURCE_ID_PREFIX):
        return source_pk
    try:
        return pk_map.lookup(apps.get_model(label), source_pk)
    except PrimaryKeyMapUnavailable:
        # Retained money history can name a source row purged before export.
        return f"{SOURCE_ID_PREFIX}{source_pk}"


def remap_event_snapshot(row, pk_map):
    event_id = row.get("event_id_snapshot")
    if event_id is not None:
        target = _historical_pk(pk_map, "events.Event", event_id)
        # A deleted or excluded event has no target ID. Carrying its numeric ID
        # would make an unrelated target event appear to own this money.
        row["event_id_snapshot"] = None if str(target).startswith(SOURCE_ID_PREFIX) else target


def remap_ledger_source(row, pk_map):
    label = LEDGER_SOURCE_MODELS.get(row["source_kind"])
    if label and row["source_id"]:
        row["source_id"] = str(_historical_pk(pk_map, label, row["source_id"]))


def remap_refund_snapshot(snapshot, pk_map):
    if not snapshot:
        return snapshot
    moved = {key: [_historical_pk(pk_map, "events.EventOrderDue", pk) for pk in snapshot[key]]
             for key in ("moved_due_ids", "due_ids") if key in snapshot}
    if "shares" not in snapshot:
        return {**snapshot, **moved}
    shares = []
    for source in snapshot["shares"]:
        share = dict(source)
        kind, separator, source_pk = share.get("item", "").partition(":")
        if separator and kind in REFUND_SHARE_ITEM_MODELS:
            pk = _historical_pk(pk_map, REFUND_SHARE_ITEM_MODELS[kind], source_pk)
            share["item"] = f"{kind}:{pk}"
        for field, label in REFUND_SHARE_FACT_MODELS.items():
            if share.get(field) is not None:
                share[field] = _historical_pk(pk_map, label, share[field])
        shares.append(share)
    return {**snapshot, **moved, "shares": shares}
