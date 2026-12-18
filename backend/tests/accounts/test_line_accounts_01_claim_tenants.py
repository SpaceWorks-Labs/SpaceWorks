"""Malformed object selectors fail closed through the normal claim-tenant check."""

import pytest

from apps.accounts.claim_route_types import BODY_OBJECT
from apps.accounts.claim_tenants import claim_tenant_matches


@pytest.mark.parametrize("body", [[1], {"machine_id": []}, {"machine_id": "invalid"}])
def test_malformed_machine_selector_cannot_resolve_a_claim_tenant(body):
    assert claim_tenant_matches(
        BODY_OBJECT, claim_makerspace_id=1, view_name="public-machine-service-request-submit",
        url_kwargs={}, body=body,
    ) is False
