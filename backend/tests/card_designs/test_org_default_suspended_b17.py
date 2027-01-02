"""A suspended organisation's shared member-card design is not printed, and staff read why."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from apps.card_designs import org_default, resolution
from apps.card_designs.serializers import CardDesignSerializer


@pytest.mark.parametrize("suspended", [True, False])
def test_the_owner_default_is_only_in_the_chain_while_the_organisation_is_not_suspended(monkeypatch, suspended):
    designs = MagicMock()
    monkeypatch.setattr(resolution.CardDesign, "objects", designs)
    monkeypatch.setattr(org_default, "owner_organization_id", lambda _space: 8)
    monkeypatch.setattr(org_default, "paused", lambda _organization: suspended)
    monkeypatch.setattr(resolution, "_published", lambda _queryset: None)
    monkeypatch.setattr(resolution, "default_document", lambda _domain: {"built": "in"})
    monkeypatch.setattr("apps.tenant_rls.context.widen", lambda _spaces: None)

    assert resolution._resolve(5, "member_cards") == ({"built": "in"}, None)

    assert any(call.kwargs.get("organization_id") == 8 for call in designs.filter.call_args_list) is not suspended


def test_staff_read_why_the_shared_design_is_not_printed(monkeypatch):
    shared = SimpleNamespace(domain="member_cards", organization_id=8, makerspace_id=5)
    monkeypatch.setattr(org_default, "paused", lambda organization: organization == 8)
    assert "suspended" in CardDesignSerializer().get_paused_reason(shared)

    monkeypatch.setattr(org_default, "paused", lambda _organization: False)
    assert CardDesignSerializer().get_paused_reason(shared) is None
