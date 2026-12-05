"""Every reviewed mounted command gets success, refusal, effect and audit proofs."""
import pytest

from tests.census.completion_contracts_census_D11 import CONTRACTS, mounted_cases
from tests.census.completion_probes_census_D11 import MissingActionConcealed, prove
from tests.census.completion_worlds_census_D11 import completion_seed, completion_world, fresh_world  # noqa: F401
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.events.conftest import event_test_host  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit, pytest.mark.area_inventory,
              pytest.mark.area_membership, pytest.mark.area_machines, pytest.mark.area_stocktake,
              pytest.mark.area_stock_transfers, pytest.mark.area_qr_print_batches]


def parameters():
    # Collect declared contracts without importing the entire product URL tree.
    # The runtime join below still executes every alias and rejects stale rows.
    for contract in CONTRACTS:
        for transport in ("browser", "native"):
            # CENSUS-D11-3 (AssetQrView concealed a local missing MANAGE_QR as 404, 593 wants 403) is FIXED: both AssetQrView
            # cases XPASSed strictly in run cif-15, so the strict xfail is retired. A regression is now a plain red.
            yield pytest.param(contract, transport, marks=[],
                               id=contract.owner + ":" + contract.method + ":" + transport)


@pytest.mark.parametrize("contract,transport", list(parameters()))
def test_each_mount_has_success_then_exact_silent_refusal(contract, transport, completion_world):
    mounts = [op for op, row in mounted_cases() if row == contract]
    assert mounts, (contract, "Declared command has no live mount")
    defects = []
    for index, operation in enumerate(mounts):
        selected = completion_world if index == 0 else fresh_world(transport)
        try:
            prove(operation, contract, selected, transport)
        except MissingActionConcealed as error:
            defects.append(error)
    if defects:
        # A known defect in one alias cannot hide a different failure in another.
        # A partly repaired contract is a red, like an individual strict XPASS.
        assert len(defects) == len(mounts), "CENSUS-D11-3 differs across mounted aliases"
        raise defects[0]
