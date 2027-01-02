"""A row that names a deleted record never stops a move, and never points at a stranger (B08-r2 F2)."""
import re
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.data_export.classification import EXPORTED_MODEL_FIELDS
from apps.tenant_migration import soft_references
from apps.tenant_migration.insertion_errors import PrimaryKeyMapUnavailable
from apps.tenant_migration.public_page_document_remap import remap_documents
from apps.tenant_migration.reference_state import ReferenceState
from apps.tenant_migration.references import SOURCE_LOCAL_SNAPSHOT_FIELDS
from apps.tenant_migration.semantic_events_programme import SLOTS
from apps.tenant_migration.semantic_remap import remap_semantic_references
from apps.tenant_migration.verification_semantic import _verify_semantic_row


class PkMap:
    def __init__(self, mapped):
        self.mapped, self.reserved = mapped, 9000

    def lookup(self, model, value):
        try:
            return self.mapped[(model._meta.label, str(value))]
        except KeyError:
            raise PrimaryKeyMapUnavailable("no mapping") from None

    def reserve_inert(self, _model):
        self.reserved += 1
        return self.reserved


def _references(rows=()):
    """The real state over an archive that holds `rows` as (label, id), without its PostgreSQL table."""
    state = ReferenceState.__new__(ReferenceState)
    state.inert_ids, state.absent_references, state._archived, state.left_out = {}, set(), {}, {}
    state.archive = SimpleNamespace(raw_rows=lambda label: [{"id": str(pk)} for name, pk in rows if name == label])
    state.get = lambda *_args: None
    state.external_snapshot = lambda *_args: None
    return state


QR, LOAN, PRINTED = "boxes.QrCode", "hardware_requests.PublicToolLoan", "operations.QrPrintBatchItem"


@pytest.mark.parametrize("label,kind,target", [
    (QR, "member_card", "makerspaces.MemberCard"), (QR, "box", "boxes.Box"),
    (QR, "product", "inventory.InventoryProduct"), (PRINTED, "member_card", "makerspaces.MemberCard"),
    (LOAN, "direct", "hardware_requests.HardwareRequest"),
])
def test_a_label_or_loan_of_a_deleted_record_arrives_with_a_number_nobody_has(label, kind, target):
    source = {"id": "5", "target_type": kind, "target_id": "70", "asset_ids": "[]", "qr_ids": "[]"}
    row = {**source, "target_id": 70, "asset_ids": [], "qr_ids": []}
    pk_map, references = PkMap({(target, "71"): 3}), _references([(target, 71)])
    assert remap_semantic_references(label, source, row, pk_map, references)
    assert (row["target_type"], row["target_id"]) == (kind, 9001)
    _verify_semantic_row(label, source, row, pk_map, references)
    assert soft_references.report(references) == [{"record": label, "deleted_record": target, "count": 1}]


def test_a_record_the_archive_holds_and_the_import_lost_still_stops_the_move():
    row = {"target_type": "box", "target_id": 70}
    with pytest.raises(PrimaryKeyMapUnavailable):
        remap_semantic_references(QR, {"id": "5", **row}, row, PkMap({}), _references([("boxes.Box", 70)]))


def test_a_payment_for_a_missing_record_without_the_exporters_mark_stops_the_move():
    """The exporter marks each payment whose subject was deleted, so this archive left a record out (B08-r3 F4)."""
    source = {"id": "5", "subject_type": "booking", "subject_id": "70", "event_id_snapshot": ""}
    row, references = {**source, "subject_id": 70, "event_id_snapshot": None}, _references()
    with pytest.raises(PrimaryKeyMapUnavailable):
        remap_semantic_references("payments.Payment", source, row, PkMap({}), references)
    with pytest.raises(PrimaryKeyMapUnavailable):
        _verify_semantic_row("payments.Payment", source, row, PkMap({}), references)
    assert soft_references.report(references) == []


def test_a_notification_link_to_a_deleted_job_is_left_out():
    source = {"id": "8", "url_path": "/admin/machine-service/requests/44"}
    row, references = dict(source), _references()
    remap_semantic_references("notifications.Notification", source, row, PkMap({}), references)
    assert row["url_path"] == ""
    _verify_semantic_row("notifications.Notification", source, row, PkMap({}), references)
    assert soft_references.report(references)[0]["deleted_record"] == "machines.MachineServiceRequest"


def test_one_deleted_record_keeps_one_number_and_others_keep_theirs():
    pk_map, references = PkMap({("events.HackathonTrack", "2"): 22}), _references([("events.HackathonTrack", 2)])
    rows = [{"track_ids": [1, 2]}, {"track_ids": [1, 3]}]
    for row in rows:
        remap_semantic_references("events.EventRoleAssignment", {}, row, pk_map, references)
    assert rows == [{"track_ids": [9001, 22]}, {"track_ids": [9001, 9002]}]


@pytest.mark.parametrize("label", sorted(soft_references.PLAIN_REFERENCES))
def test_a_plain_number_is_mapped_or_made_harmless(label):
    field, target = soft_references.PLAIN_REFERENCES[label]
    assert not apps.get_model(label)._meta.get_field(field).is_relation
    row = {field: 7}
    soft_references.remap_plain(label, row, soft_references.mapper(label, PkMap({(target, "7"): 70}), _references()))
    assert row == {field: 70}
    soft_references.remap_plain(label, row, soft_references.mapper(label, PkMap({}), _references()))
    assert row == {field: 9001}


def test_a_page_maps_its_pictures_and_leaves_deleted_ones_out():
    from uuid import uuid4

    from apps.makerspaces.public_page_contract import empty_document, reference_slots

    def section(kind, **payload):
        return {"id": str(uuid4()), "type": kind, "enabled": True, "payload": {"title": "", **payload}}

    def file(pk):
        return {"id": str(uuid4()), "label": "Plan", "kind": "asset", "asset_id": pk, "public": True}

    document = {**empty_document("makerspace"), "cover_mode": "asset", "cover_asset_id": 4}
    document["sections"] += [
        section("gallery", items=[{"asset_id": 4, "caption": ""}, {"asset_id": 5, "caption": ""}]),
        section("image_text", asset_id=4, image_side="left", markdown=""),
        section("downloads", entries=[file(4), file(5)]),
    ]
    row = {"document": document, "schema_version": 1}
    pk_map = PkMap({("makerspaces.MakerspacePublicPageAsset", "5"): 55})
    remap_documents("makerspaces.MakerspacePublicPageRevision", row, pk_map, _references())
    assert row["document"]["cover_mode"] == "inherit"
    assert list(reference_slots(row["document"])[0].values()) == [55, 55]


# Every exported plain column named like a reference is mapped, or is listed here because it names no row.
MAPPED_ELSEWHERE = {
    "audit.AuditLog.target_id", "boxes.QrCode.target_id", "operations.QrPrintBatchItem.target_id",
    "hardware_requests.PublicToolLoan.target_id", "hardware_requests.PublicToolLoan.asset_ids",
    "hardware_requests.PublicToolLoan.qr_ids", "machines.ConsumableCostRecord.source_id",
    "machines.ServiceRequestFile.owner_user_id", "payments.Payment.subject_id",
    "payments.Payment.event_id_snapshot", "payments.LedgerEntry.event_id_snapshot",
    "payments.LedgerEntry.source_id", "tenant_migration.ExternalTenantReference.target_object_id",
    "events.EventFormRevision.selector_id", "events.CertificateIssueBatchItem.subject_id",
    "event_reimbursements.ClaimDecision.project_snapshot_ref",
    "event_reimbursements.ClaimDecision.attendance_checkin_event_id",
    "event_reimbursements.ClaimDecision.core_obligation_id",
    "event_reimbursements.ClaimAppeal.resolved_by_cancellation_revision_id",
    "events.EventAttendanceCorrection.invalidated_through_checkin_id",
}
NOT_CARRIED = {  # dropped, emptied or reset by the import: target_projection, omitted_fields, row_dispositions
    "integrations.EmailLog", "integrations.MessagingConsent", "integrations.MessagingDelivery",
    "integrations.NotificationDelivery", "integrations.NotificationEnvelope", "accounts.DeviceGrant",
}
OUTSIDE_IDS = re.compile(  # another system's id, a one-time operation number, a form's own question key,
    # a row's own random number, the shared number of one mentor run
    r"(operation|app|client|credential|rp|provider|provider_message|provider_payment|provider_event|provider_dispute"
    r"|external_job|multipart_upload|external_order|external_payment|external_refund|stripe_\w+|razorpay_key|connect_account"
    r"|business_account|telegram_(group_)?chat|tax|question|answered_question|public|version|request|attempt"
    r"|attestation_key|legacy_\w+|run|resource|form|source_user|source_membership|source_object)_ids?$")
REVIEWED = {
    "card_designs.CardDesignAsset.asset_id": "its own public number",
    "events.EventCheckInEvent.session_id": "a random number of the desk's session, which never travels",
    "events.EventContributorRequirementCompletion.reference_id": "a training number typed by staff; the "
                                                                  "posting's own list arrives empty",
    "events.EventRequirementOverride.reference_id": "the same training number",
}


def _named_like_a_reference(name):
    return name.endswith(("_id", "_ids", "_id_snapshot", "_snapshot_ref", "source_ref"))


def test_every_exported_plain_reference_has_an_answer():
    known = MAPPED_ELSEWHERE | set(REVIEWED) | {f"{label}.{path.split('.')[0]}" for label, paths in SLOTS.items()
                                                for path in paths}
    known |= {f"{label}.{field}" for label, (field, _target) in soft_references.PLAIN_REFERENCES.items()}
    known |= {f"{label}.{field}" for label, field in SOURCE_LOCAL_SNAPSHOT_FIELDS}
    open_ = []
    for label, names in EXPORTED_MODEL_FIELDS.items():
        if label in NOT_CARRIED:
            continue
        for name in names.split():
            field = apps.get_model(label)._meta.get_field(name)
            if (_named_like_a_reference(name) and not field.is_relation and f"{label}.{name}" not in known
                    and not OUTSIDE_IDS.search(name)):
                open_.append(f"{label}.{name}")
    assert not open_, "\n".join(sorted(open_))
