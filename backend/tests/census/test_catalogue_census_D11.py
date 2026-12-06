"""Use the actual presentation guard over every emitter, including wrappers."""
import pytest

from apps.audit.presentation_guards import presentation_catalog_errors

pytestmark = pytest.mark.area_audit


def test_every_catalogued_action_and_emitter_agree(record_property):
    # This walks production AST and verifies literal actions, dynamic exact
    # sets, reviewed wrapper prefixes, metadata leaves and reference policy.
    errors = presentation_catalog_errors()
    import json
    record_property("D11_catalogue_errors", json.dumps(errors))
    assert errors == [], errors  # The previously tolerated operations/hosting drift is catalogued; any drift now fails.
