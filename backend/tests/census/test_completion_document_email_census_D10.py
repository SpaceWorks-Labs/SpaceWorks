"""Decision 530's existing independent oracle, enrolled against live states/events."""
import ast
import inspect
import textwrap
from itertools import product

import pytest

from apps.integrations import document_email_state as workflow
from apps.integrations.models_document_email import DocumentEmailIntent
from tests.billing_docs.conftest import document, lane, payment  # noqa: F401 -- real ledger fixtures
from tests.billing_docs.test_document_email_state import (
    EVENTS, EXPECTED, STATES,
    test_every_changing_transition_and_every_illegal_pair as assert_changing,
    test_every_unchanging_event_requires_its_exact_state_and_owner as assert_unchanging,
    test_stale_generation_refuses_every_owner_and_completion as assert_stale,
)
from tests.census.discovery_census_D10 import choices

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger, pytest.mark.area_notifications, pytest.mark.area_email]
UNCHANGING = {"inspect", "complete", "attempt", "skip_log"}


def live_events():
    """All literal event comparisons plus table keys; an unknown event fails the oracle join."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(workflow.decide)))
    result = {event for _state, event in workflow.TRANSITIONS}
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "event":
            for comparator in node.comparators:
                if isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
                    result.add(comparator.value)
                elif isinstance(comparator, (ast.Set, ast.Tuple, ast.List)):
                    assert all(isinstance(item, ast.Constant) and isinstance(item.value, str)
                               for item in comparator.elts), "Computed event comparison needs a reviewed constructor"
                    result.update(item.value for item in comparator.elts)
                else:
                    raise AssertionError("Computed event comparison needs a reviewed constructor")
    return tuple(sorted(result))


def test_document_email_registry_has_the_independent_decision_530_contract():
    assert set(choices(DocumentEmailIntent, "state")) == set(STATES) == set(EXPECTED)
    assert workflow.TRANSITIONS == {(state, event): target for state, events in EXPECTED.items()
                                    for event, target in events.items()}
    assert set(live_events()) == (set(EVENTS) - {"invalid"}) | UNCHANGING


@pytest.mark.parametrize("state,event", list(product(choices(DocumentEmailIntent, "state"),
                                                   (*live_events(), "invalid"))))
def test_document_email_from_every_live_state_and_event(document, lane, state, event):
    if event in UNCHANGING:
        assert_unchanging(document, lane, state, event)
    else:
        assert event in EVENTS, (state, event, "missing independent oracle")
        assert_changing(document, lane, state, event)
    # Asserted by the delegated matrix; retaining an explicit check makes the proof
    # pointer guard verify this local wrapper as well as the referenced oracle.
    assert DocumentEmailIntent.objects.filter(document=document).count() == 1


@pytest.mark.parametrize("state,event", list(product(choices(DocumentEmailIntent, "state"), live_events())))
def test_document_email_stale_generation_cannot_dispatch_any_live_event(document, state, event):
    assert_stale(document, state, event)
    row = DocumentEmailIntent.objects.get(document=document)
    assert (row.state, row.generation) == (state, 2)
