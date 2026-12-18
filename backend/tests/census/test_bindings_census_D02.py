"""Real helper chains retain URL selector provenance without executing handlers."""
import pytest

from apps.event_reimbursements.views_receipts import ReceiptDetailView
from apps.events.contributions.views_admin import RoleDetailView
from apps.events.models import Event
from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.hackathons.views_teams import TeamDetailView
from apps.events.hackathons.team_models import HackathonTeam
from tests.census.adapters.d02_bindings import selector_models
from tests.census.adapters.d02_contracts import receipt_contract
from tests.census.adapters.d02_references import ReferenceContract

pytestmark = pytest.mark.area_api_contract


@pytest.mark.parametrize("cls, method, selector, model", [
    (ReceiptDetailView, "delete", "pk", Event),
    (RoleDetailView, "patch", "assignment_id", EventRoleAssignment),
    (TeamDetailView, "patch", "team_id", HackathonTeam),
])
def test_scoped_selector_follows_the_actual_helper_argument(cls, method, selector, model):
    assert selector_models(cls, method, selector) == {model}


@pytest.mark.parametrize("owner, method", [
    ("apps.events.contributions.views_admin.RolesView", "POST"),
    ("apps.events.contributions.views_admin.RoleDetailView", "PATCH"),
    ("apps.events.contributions.views_admin.PostingsView", "POST"),
])
def test_reference_receipt_oracle_reaches_the_shared_command_writer(owner, method):
    contract = receipt_contract(owner, method)
    assert isinstance(contract, ReferenceContract)
    assert (contract.conflict_status, contract.conflict_code, contract.changed_field) == (
        409, "idempotency_conflict", "expected_version")
    assert "events/contributions/commands.py" in contract.source.replace("\\", "/")


@pytest.mark.parametrize("owner, source", [
    ("apps.events.programme.views.PublishingView", "events/programme/commands.py"),
    ("apps.events.judging.views_results.ResultsFinalize", "events/judging/boundary.py"),
])
def test_full_json_event_receipts_have_their_own_result_oracle(owner, source):
    from tests.census.adapters.d02_event_receipts import EventResponseContract
    method = "PATCH" if owner.endswith("PublishingView") else "POST"
    contract = receipt_contract(owner, method)
    assert isinstance(contract, EventResponseContract)
    assert (contract.conflict_status, contract.conflict_code, contract.changed_field) == (
        409, "idempotency_conflict", "expected_version")
    assert source in contract.source.replace("\\", "/")
