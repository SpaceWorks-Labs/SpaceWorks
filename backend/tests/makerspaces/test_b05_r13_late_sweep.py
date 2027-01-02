"""The refund sweep is the second net for money confirmed after leaving (backend-B05-r13 F2). No database."""
from unittest.mock import MagicMock, Mock

from django.utils import timezone

from apps.makerspaces import membership_left_charges as left
from apps.payments import refund_case_sweeper


def test_one_failing_charge_does_not_stop_the_sweeper(monkeypatch):
    rows = MagicMock()
    rows.values_list.return_value = [1, 2, 3, 4]
    monkeypatch.setattr(left, "late_money", lambda *_args, **_kwargs: rows)
    late = Mock(side_effect=[RuntimeError, None, "case", "beyond the limit"])
    monkeypatch.setattr(left, "open_case_for_late_money", late)
    counts = {"opened": 0, "failed": 0}
    refund_case_sweeper._open_late_membership_cases(None, since=timezone.now(), limit=1, counts=counts)
    assert counts == {"opened": 1, "failed": 1} and late.call_count == 3
