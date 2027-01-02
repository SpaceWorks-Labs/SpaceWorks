from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from apps.audit.services import record
from apps.data_export.reference_provenance import ReferenceProvenanceWriter
from apps.tenant_migration.audit_references import AUDIT_META_REFERENCES, SOURCE_ID_PREFIX, AuditReferenceDisposition
from apps.tenant_migration.identity_decision_validation import validate_membership_dispositions
from apps.tenant_migration.insertion_errors import PrimaryKeyMapUnavailable
from apps.tenant_migration.models_import_job import ImportIdentityDecision
from apps.tenant_migration.protocol_errors import MembershipDependencyError
from apps.tenant_migration.semantic_remap import remap_semantic_references
from tests.return_helpers import make_product, make_space


class PkMap:
    def __init__(self, values):
        self.values = values

    def lookup(self, model, source_pk):
        try:
            return self.values[model._meta.label, str(source_pk)]
        except KeyError as exc:
            raise PrimaryKeyMapUnavailable(model._meta.label) from exc


@pytest.mark.django_db
def test_deleted_portable_audit_target_keeps_typed_source_provenance(tmp_path):
    space = make_space("fxm-deleted-target")
    product = make_product(space)
    source_id = str(product.pk)
    event = record(None, "inventory.updated", makerspace=space, target=product)
    product.delete()
    writer = ReferenceProvenanceWriter(tmp_path, space.pk)
    try:
        writer.prepare_rows("audit.AuditLog", [event])
        assert writer.project(event, "target_id", event.target_id) == ""
        assert writer.project(event, "target_type", event.target_type) == ""
    finally:
        writer.close()
    entry = json.loads(writer.path.read_text(encoding="utf-8"))
    assert entry == {
        "source_model_label": "audit.AuditLog",
        "source_object_id": str(event.pk),
        "field_name": "target_type+target_id",
        "kind": "audit_deleted_or_out_of_scope_target",
        "detail": {"source_target_id": source_id, "source_target_type": "inventory.inventoryproduct",
                   "target_model_label": "inventory.InventoryProduct"},
    }
    source = {"id": str(event.pk)}
    row = {"action": event.action, "actor_id": None, "target_type": "", "target_id": "", "meta": {}}
    references = SimpleNamespace(get=lambda *_key: entry, unresolved_audit_meta_ids=0)
    assert remap_semantic_references("audit.AuditLog", source, row, PkMap({}), references)
    assert row["meta"]["source_target_provenance"] == {
        "id": f"source:{source_id}", "model": "inventory.InventoryProduct",
    }


def test_audit_consumable_ids_in_list_rows_remap_without_changing_other_values():
    writer = object.__new__(ReferenceProvenanceWriter)
    writer._audit_meta = AUDIT_META_REFERENCES
    writer._source_id_prefix = SOURCE_ID_PREFIX
    writer._audit_disposition = AuditReferenceDisposition
    writer._unavailable_meta_ids = set()
    action = "machine_service.consumption_recorded"
    source = {"request_id": 3, "consumptions": [{"machine_consumable_id": 11, "quantity": "2.5",
                                               "historic_tool_id": 7}]}
    projected = writer._project_audit_meta(action, source)
    assert source["consumptions"][0]["historic_tool_id"] == 7
    assert projected["consumptions"][0]["historic_tool_id"] == "source:7"
    row = {"action": action, "actor_id": None, "target_type": "", "target_id": "", "meta": projected}
    mapping = PkMap({("machines.MachineServiceRequest", "3"): 32, ("machines.MachineConsumable", "11"): 77})
    state = SimpleNamespace(unresolved_audit_meta_ids=0)
    assert remap_semantic_references("audit.AuditLog", {}, row, mapping, state)
    assert state.unresolved_audit_meta_ids == 0
    assert row["meta"] == {"request_id": 32, "consumptions": [
        {"machine_consumable_id": 77, "quantity": "2.5", "historic_tool_id": "source:7"},
    ]}


@pytest.mark.parametrize("staff", [False, True])
def test_b1_required_membership_validation_respects_the_scope_drop_condition(staff):
    rows = {
        "accounts.User": [{"id": "7", "account_kind": "member"}],
        "makerspaces.MakerspaceMembership": [{"id": "41", "user_id": "7"}],
        "machines.MembershipMachineTypeScope": [{"id": "51", "membership_id": "41", "_staff_account": staff}],
    }
    archive = SimpleNamespace(rows=lambda label: rows.get(label, ()))
    decisions = [{
        "source_user_id": "7", "membership_disposition": ImportIdentityDecision.MembershipDisposition.NO_MEMBERSHIP,
        "identity_resolution": ImportIdentityDecision.IdentityResolution.CREATE_WALK_IN,
    }]
    if staff:
        with pytest.raises(MembershipDependencyError, match=r"machines\.MembershipMachineTypeScope=1"):
            validate_membership_dispositions(archive, decisions)
    else:
        validate_membership_dispositions(archive, decisions)


def test_f15_ledger_pk_sources_rebind_and_deleted_sources_stay_inert():
    mapping = PkMap({("procurement.ToBuyItem", "34"): 79})
    for source_id, expected in (("34", "79"), ("35", "source:35"), ("source:34", "source:34")):
        row = {"source_kind": "procurement.to_buy", "source_id": source_id}
        assert remap_semantic_references("payments.LedgerEntry", {}, row, mapping, {})
        assert row["source_id"] == expected
    row = {"source_kind": "events.reimbursement_direct_booking", "source_id": "56fad10a-6c1a-426e-9fd7-84000ae836e3"}
    original = dict(row)
    assert remap_semantic_references("payments.LedgerEntry", {}, row, mapping, {})
    assert row == original


def test_f16_imported_refund_share_still_lowers_the_next_price_drop_baseline():
    from decimal import Decimal
    from apps.payments.price_drop.shares import prior_shares, standing

    snapshot = {"shares": [
        {"source": "price_drop", "item": "booking:34", "booking_id": 34, "after": "8.00", "share": "2.00"},
        {"source": "price_drop", "item": "membership_charge:11", "plan_id": 41, "term_id": 46,
         "after": "19.00", "share": "1.00"},
    ]}
    before = deepcopy(snapshot)
    row = {"policy_snapshot": snapshot}
    mapping = PkMap({("bookings.Booking", "34"): 79, ("payments.Payment", "11"): 80,
                     ("makerspaces.MembershipPlan", "41"): 81, ("makerspaces.MembershipTerm", "46"): 82})
    assert remap_semantic_references("payments.RefundCase", {}, row, mapping, {})
    assert snapshot == before
    booking, membership = row["policy_snapshot"]["shares"]
    assert (booking["item"], booking["booking_id"]) == ("booking:79", 79)
    assert (membership["item"], membership["plan_id"], membership["term_id"]) == ("membership_charge:80", 81, 82)
    case = SimpleNamespace(policy_snapshot=row["policy_snapshot"])
    payment = SimpleNamespace(refund_cases=SimpleNamespace(all=lambda: [case]))
    assert standing("10.00", prior_shares(payment, "booking:79")) == (Decimal("8.00"), Decimal("2.00"))
