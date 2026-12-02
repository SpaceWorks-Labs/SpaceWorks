"""Use the actual presentation guard over every emitter, including wrappers."""
import pytest

from apps.audit.presentation_guards import presentation_catalog_errors

pytestmark = pytest.mark.area_audit


class OperationsCatalogueDrift(AssertionError):
    """Only the reviewed operations, hosting and organization notice drift."""


def test_every_catalogued_action_and_emitter_agree(record_property):
    # This walks production AST and verifies literal actions, dynamic exact
    # sets, reviewed wrapper prefixes, metadata leaves and reference policy.
    errors = presentation_catalog_errors()
    import json
    record_property("D11_catalogue_errors", json.dumps(errors))
    known = {
        "NON_LITERAL_META_ACTIONS drifted: ['operations.failure_alerted']",
        "WRAPPER_SITE_PREFIXES drifted: ['managed_hosting/billing_notices.py', 'organizations/authority_notices.py']",
        "literal audit actions without a catalogue entry: ['operations.failure_alerted', 'operations.failure_observed', "
        "'operations.failure_opened', 'operations.failure_recovered', 'operations.quota_warning']",
    }
    assert set(errors) <= known, errors  # Any unrelated drift is an ordinary failure.
    if errors:
        raise OperationsCatalogueDrift(errors)
    assert errors == []
