"""D15: who the staff notices are for, checked on the real visibility rule without a database."""
from unittest.mock import patch

import pytest

from apps.accounts import rbac
from apps.notifications import legacy_feed_scope as scope

ACTIONS = rbac.Action


def visible(actions, event):
    with patch.object(scope.rbac, "effective_actions", return_value=set(actions)):
        return scope.event_visible(object(), 1, event)


@pytest.mark.parametrize("event", ["platform.payment_account_changed", "platform.sender_changed",
                                   "reports.schedule_paused", "reports.recipients_dropped"])
def test_space_notices_are_for_the_space_manager_only(event):
    assert visible({ACTIONS.MANAGE_MAKERSPACE}, event)
    assert not visible({ACTIONS.VIEW_INVENTORY, ACTIONS.EDIT_INVENTORY, ACTIONS.MANAGE_PRINTING}, event)
