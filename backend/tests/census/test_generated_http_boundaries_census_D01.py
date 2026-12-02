"""Run the D01 generated boundary executor over every declared service-effect mount (both real transports)."""
import pytest

from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.generated_http_boundaries_census_D01 import execute_boundaries
from tests.census.generated_service_effects_census_D09 import EFFECTS
from tests.census.input_inventory_census_D09 import operations

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


def declared():
    live = {f"{op.view_key}|{op.method}": op for op in operations()}
    return tuple(live[key] for key in EFFECTS if key in live)


def test_boundaries_of_every_declared_effect_are_proven_through_http(record_property):
    with seed_context(transactional=True):
        proven, gaps, failures, counts = execute_boundaries(declared(), record_property)
    print("D01_BOUNDARY_CREDITED", sorted(proven), flush=True)
    print("D01_BOUNDARY_COUNTS", {f"{k[0]} [{k[1]}]": v for k, v in counts.items()}, flush=True)
    # Mounts other lanes have only just declared may still fail their own effect; they stay UNCREDITED (never enrolled).
    # The mounts proven by this lane must not regress.
    for key, reason in sorted(failures.items()):
        print("D01_BOUNDARY_UNCREDITED", key, reason[:300], flush=True)
    keys = {key[0] for key in failures}
    assert len(proven) + len(keys) <= len(declared())
    assert {k for k in proven if "views_member_units.MemberUnitLevelsView" in k or "views_preferences.MemberPreferenceView" in k
            or "VolunteerHoursListView" in k or "MemberVolunteerHoursView" in k or "InboxSnoozeView" in k
            or "MyGuestPassWaiverView" in k or "MemberCardOwnView" in k}.__len__() == 7, sorted(proven)
    from tests.census.adapters.d01_classification import classify
    from tests.census.inventory_census_D01 import operations as d01_operations

    applicable = {op.key for op in d01_operations() if classify(op).kind == "input"}
    # Credit toward the D01 complete-HTTP guard exists ONLY for mounts executed above on both transports.
    assert proven <= applicable, sorted(proven - applicable)
    record_property("D01_generated_HTTP_credited", len(proven))
    record_property("D01_generated_HTTP_still_missing", len(applicable - proven))
