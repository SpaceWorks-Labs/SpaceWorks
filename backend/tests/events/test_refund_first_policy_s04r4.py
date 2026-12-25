"""screens-04-r4 F4: an event's own refund policy never starts with terms nobody chose. No database needed."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rest_framework.exceptions import ValidationError

from apps.events import cancellation_policy as policy

TERMS = {"full_before_minutes": 1440, "partial_before_minutes": 60, "partial_percent": 50, "cancellation_fee": 0}


@pytest.fixture
def row(monkeypatch):
    stored = SimpleNamespace(refund_override=False, policy_text="", save=MagicMock(), **dict.fromkeys(TERMS, 0))
    manager = MagicMock()
    manager.select_for_update.return_value.get_or_create.return_value = (stored, True)
    monkeypatch.setattr("apps.events.models.EventSalesSettings", SimpleNamespace(objects=manager))
    monkeypatch.setattr("apps.makerspaces.guards.require_module_locked", lambda *_args: object())
    monkeypatch.setattr("apps.events.feature_gates.require_feature", lambda *_args: None)
    monkeypatch.setattr("apps.audit.services.record", MagicMock())
    monkeypatch.setattr(policy, "has_sales", lambda _event: False)
    return stored


def _set(values, enabled=None):
    event = SimpleNamespace(makerspace_id=1, makerspace=None)
    return policy.set_override.__wrapped__(event, actor=None, values=values, enabled=enabled)


@pytest.mark.parametrize("sent", [{}, {"partial_percent": 60}])
def test_switching_on_without_every_term_is_refused_and_stores_nothing(row, sent):
    with pytest.raises(ValidationError) as refused:
        _set(sent, enabled=True)
    assert set(refused.value.detail) == set(TERMS) - set(sent)
    row.save.assert_not_called()


def test_a_policy_that_is_on_takes_one_changed_term(row):
    _set(TERMS, enabled=True)
    _set({"partial_percent": 60})
    assert (row.refund_override, row.full_before_minutes, row.partial_percent) == (True, 1440, 60)
