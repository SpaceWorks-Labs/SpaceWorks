"""Every mounted evidence write reuses the exact owning-area HTTP proofs."""
import pytest

from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.census.route_inventory_census_D11 import routes
from tests.evidence import test_route_authority_cx9_wp1r3b as proof
from tests.events.conftest import event_test_host  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_evidence_uploads, pytest.mark.area_audit]
EXEMPTIONS = {
    ("evidence_admin:evidence-retention-preview", "POST"):
        "Computes candidate counts without changing policy, retention state, evidence or storage.",
}
CASES = tuple(("evidence_admin:" + name, method) for name, method in proof.CASES
              if method not in {"GET", "HEAD", "OPTIONS"})


def test_evidence_write_cases_match_the_resolver():
    mounted = [route.key for route in routes() if route.owner.startswith("apps.evidence.")]
    assert set(CASES) == set(mounted)
    assert len(CASES) == len(mounted) == len(set(mounted))


@pytest.mark.parametrize("operation", CASES, ids=lambda value: ":".join(value))
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_each_evidence_write_has_exact_success_audits(operation, native, monkeypatch):
    case = (operation[0].removeprefix("evidence_admin:"), operation[1])
    manager = next(role for role in ROLE_CATALOG if role.slug == "space_manager")
    # Existing assertions include complete action lists and the full domain/audit
    # snapshot on refusal. These functions replace storage SDK boundaries only.
    proof.test_each_evidence_method_has_exact_role_and_effect(native, manager, case, monkeypatch)


@pytest.mark.parametrize("operation", CASES, ids=lambda value: ":".join(value))
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_each_evidence_write_refuses_foreign_tenants_without_audit(operation, native, monkeypatch):
    case = (operation[0].removeprefix("evidence_admin:"), operation[1])
    proof.test_every_evidence_method_conceals_foreign_tenant_before_storage(native, case, monkeypatch)
