"""backend-B17 r5 F2: space changes take the organisation lock of link changes before reading the design."""
from unittest.mock import MagicMock

from apps.card_designs import org_default, org_default_home
from apps.card_designs.models import CardDesign
from apps.organizations.models import Organization


def _record(monkeypatch):
    order = []
    organizations, designs = MagicMock(), MagicMock()
    organizations.select_for_update.side_effect = lambda **_: order.append("organization") or MagicMock()

    def design(*_, **__):
        order.append("design")
        rows = MagicMock()
        rows.values_list.return_value.first.return_value = None
        rows.filter.return_value.first.return_value = None
        return rows

    designs.filter.side_effect = design
    designs.select_for_update.side_effect = design
    monkeypatch.setattr(Organization, "objects", organizations)
    monkeypatch.setattr(CardDesign, "objects", designs)
    return order


def test_an_archive_locks_the_organisation_before_reading_the_holder(monkeypatch):
    order = _record(monkeypatch)
    monkeypatch.setattr(org_default, "owner_organization_id", lambda _space: 8)
    org_default_home.follow_space_use.__wrapped__(None, 4)
    assert order == ["organization", "design"]


def test_a_move_locks_the_organisation_before_the_design(monkeypatch):
    order = _record(monkeypatch)
    org_default_home.rehome.__wrapped__(None, 8)
    assert order == ["organization", "design"]
