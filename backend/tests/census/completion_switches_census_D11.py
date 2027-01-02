"""Gate-off is typed and silent; restoration retains the entire domain snapshot."""
from tests.census.audit_contract_census_D11 import assert_delta, audit_rows
from tests.census.completion_effects_census_D11 import rows
from tests.census.generated_proofs_census_D11 import committed_send
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch

GATES = {
    "machine_types": ("machines",), "quantity": ("public_inventory",),
    "containers": ("containers",), "qr_batches": ("qr_print_batches",),
    "stocktakes": ("stocktake",), "transfers": ("stock_transfers",),
    "units": ("membership", "membership.units"), "assets": ("asset_units",),
}


def prove_gates(case):
    owner = case.contract.owner.rsplit(".", 1)[-1]
    gates = GATES[case.contract.family]
    if owner in {"InventoryAssetDetailView", "InventoryAssetStatusActionView", "InventoryAssetRetireView"}:
        gates = ("public_inventory", *gates)
    retained = rows()
    for gate in gates:
        original = switch(case.world.space, gate)
        try:
            before, audits = snapshot(authenticated_read=True), audit_rows()
            with no_domain_writes():
                response = committed_send(case)
            kind = "feature" if "." in gate else "module"
            assert response_pair(response) == (404, kind + "_disabled"), getattr(response, "data", None)
            assert response.data[kind] == gate
            assert snapshot(authenticated_read=True) == before
            assert_delta(audits, [])
            assert rows() == retained
        finally:
            switch(case.world.space, gate, original=original)
        assert rows() == retained
