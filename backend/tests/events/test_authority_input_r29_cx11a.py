"""Keep the live delivery-mode authorization input in the portable-import review."""
import pytest

pytestmark = pytest.mark.area_events


def test_delivery_mode_is_discovered_and_its_missing_declaration_fails_closed():
    from apps.tenant_migration.authority_guards import (
        AuthorityRegistryError, DECLARED_AUTHORITY_FIELDS,
        discover_exported_authority_fields, validate_authority_registry,
    )
    edge = ("events.Event", "delivery_mode")
    assert edge in discover_exported_authority_fields()
    assert DECLARED_AUTHORITY_FIELDS[edge] == (
        "Delivery configuration participates in event admission; retained content grants no target authority "
        "and target capabilities are rechecked.")
    validate_authority_registry()
    removed = {key: value for key, value in DECLARED_AUTHORITY_FIELDS.items() if key != edge}
    with pytest.raises(AuthorityRegistryError) as caught:
        validate_authority_registry(removed)
    assert str(caught.value) == (
        "exported authorization inputs are undeclared: [('events.Event', 'delivery_mode')]")
