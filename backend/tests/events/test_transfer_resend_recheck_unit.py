"""A new link for a waiting ticket offer: the space is locked first, and only an acceptable offer gets one. No database."""
from datetime import timedelta
from types import SimpleNamespace as Row

from django.utils import timezone

from apps.events import transfer_recipient, transfer_resend, transfer_window
from apps.events.orders_errors import OrderRefused
from apps.makerspaces.models import Makerspace

NOW = timezone.now()


def _offer(**registration):
    values = dict(member_id=4, event=Row(starts_at=NOW + timedelta(days=2)))
    return Row(from_member_id=4, registration=Row(**{**values, **registration}))


def test_an_offer_that_could_not_be_accepted_gets_no_new_mail(monkeypatch):
    monkeypatch.setattr(transfer_window, "require_transfers", lambda _row: None)
    monkeypatch.setattr(transfer_recipient, "require_nothing_owed", lambda _row: None)
    assert transfer_resend._acceptable(_offer())
    assert not transfer_resend._acceptable(_offer(member_id=6))
    assert not transfer_resend._acceptable(_offer(event=Row(starts_at=NOW - timedelta(minutes=1))))

    def refuse(_row):
        raise OrderRefused("transfer_not_allowed", "No.")

    monkeypatch.setattr(transfer_window, "require_transfers", refuse)
    assert not transfer_resend._acceptable(_offer())


def test_the_new_link_locks_the_space_before_the_offer(monkeypatch):
    asked = []

    def lock(rows, **options):
        asked.append(options)
        return Row(first=lambda: None)

    monkeypatch.setattr(transfer_resend, "lock_audited_rows", lock)
    assert transfer_resend._replace.__wrapped__(Makerspace(pk=1), 2) is False
    assert asked == [{"role": "write", "of": ("self",)}]
