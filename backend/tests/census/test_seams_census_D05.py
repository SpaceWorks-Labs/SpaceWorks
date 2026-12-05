"""A new charge producer, domain, or exception needs a reviewable case."""
import ast

import pytest

from apps.payments.availability import CHARGE_DOMAINS, SUBJECT_DOMAINS
from apps.payments.models import Payment
from tests.census.seams_census_D05 import SEAMS, SEAM_EXEMPTIONS, SUBJECT_SEAMS
from tests.census.source_census_D05 import charge_seams, dotted, functions

pytestmark = pytest.mark.area_payments_ledger


def test_exact_ledger_seam_inventory_and_exemption_reasons():
    assert set(charge_seams()) == set(SEAMS)
    assert set(SEAM_EXEMPTIONS) <= set(SEAMS)
    assert all(reason.strip() and "\n" not in reason for reason in SEAM_EXEMPTIONS.values())
    assert {domain for domain, _gate in SEAMS.values()} == set(CHARGE_DOMAINS)
    assert set(SUBJECT_SEAMS) == set(Payment.SubjectType.values) == set(SUBJECT_DOMAINS)
    assert set(SUBJECT_SEAMS.values()) <= set(SEAMS)
    assert {subject: SEAMS[seam][0] for subject, seam in SUBJECT_SEAMS.items()} == SUBJECT_DOMAINS


@pytest.mark.parametrize("key", sorted(charge_seams()))
def test_each_decided_seam_names_a_real_tracking_boundary(key):
    domain, gate = SEAMS[key]
    operation = functions()[gate]
    tracking = [call for call in operation.calls if dotted(call.func).endswith("charge_tracking_enabled")]
    assert len(tracking) == 1
    call = tracking[0]
    value = call.args[1]
    if isinstance(value, ast.Constant):
        assert value.value == domain
    else:
        assert dotted(value) == "DOMAIN"
        from tests.census.source_census_D05 import sources
        constants = {node.targets[0].id: ast.literal_eval(node.value)
            for node in sources()[operation.path].body if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Constant)}
        assert constants["DOMAIN"] == domain
    if key in SEAM_EXEMPTIONS:
        assert SEAM_EXEMPTIONS[key].strip()
    elif key != gate:
        caller = functions()[gate]
        assert any(dotted(item.func).split(".")[-1] == functions()[key].name for item in caller.calls) or (
            key == "machines/sessions_billing.py:raise_charge" and any(
                dotted(item.func) == "billing_active" for item in functions()[key].calls))
