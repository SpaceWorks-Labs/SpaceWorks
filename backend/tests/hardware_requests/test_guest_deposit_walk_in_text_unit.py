"""persona-fx-borrowers F2 without a database: a walk-in on a deposit pass is told why, not "no deposit set"."""

from types import SimpleNamespace

import pytest

from apps.hardware_requests import guest_lending
from apps.makerspaces.guest_pass_policy import GuestPassError


def test_a_walk_in_is_told_walk_ins_are_not_charged():
    walk_in = SimpleNamespace(is_walk_in=True)
    with pytest.raises(GuestPassError) as caught:
        guest_lending._deposit_priced(SimpleNamespace(requester=walk_in, makerspace=None))
    assert "Walk-ins are not charged" in str(caught.value.detail)
