"""backend-B25 F6: a lost guard or an expired budget stops the reminder sweep."""
from contextlib import nullcontext
from unittest.mock import MagicMock

import pytest

from apps.member_answers import reminders
from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost


@pytest.mark.parametrize("stop", [BudgetExpired, GuardLost])
def test_the_sweep_stops_instead_of_moving_to_the_next_space(monkeypatch, stop):
    spaces = MagicMock()
    spaces.filter.return_value.order_by.return_value = [MagicMock(pk=1), MagicMock(pk=2)]
    monkeypatch.setattr("apps.makerspaces.servability.servable_queryset", lambda *_rest, **_more: spaces)
    monkeypatch.setattr("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: [1, 2])
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.fanout_tenant_write",
                        lambda pk, **kwargs: nullcontext(True))
    remind = MagicMock(side_effect=stop("stop"))
    monkeypatch.setattr(reminders, "remind_space", remind)

    with pytest.raises(stop):
        reminders.send_details_reminders()
    assert remind.call_count == 1
