"""Closing an unpaid pass during a sale asks for the space no more strongly than the sale holds it. No database."""
from unittest.mock import MagicMock

from apps.makerspaces import guest_pass_lifecycle
from apps.makerspaces.models import GuestPass


def test_an_expiring_pass_takes_the_same_space_lock_as_the_sale(monkeypatch):
    asked, rows = [], MagicMock()
    rows.select_for_update.return_value.get.return_value.status = GuestPass.Status.EXPIRED
    monkeypatch.setattr(guest_pass_lifecycle, "GuestPass", MagicMock(LIVE_STATUSES=GuestPass.LIVE_STATUSES))
    monkeypatch.setattr(guest_pass_lifecycle, "lock_related_makerspaces",
                        lambda _rows, **options: (asked.append(options), rows)[1])
    assert guest_pass_lifecycle._expire_pass.__wrapped__(5, None) is False
    assert asked == [{"role": "write", "no_key": True}]
