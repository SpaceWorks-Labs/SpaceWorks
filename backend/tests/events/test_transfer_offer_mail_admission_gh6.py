"""The offer mail is written although the command's admission ends before the commit (gh6)."""
from apps.encryption.events_admission import strict_scope
from apps.events.transfers import offer_transfer, offer_transfer_once
from apps.integrations.models import EmailLog
from tests.events.orders_helpers import settings_for
from tests.events.test_transfers import _registered, pytestmark  # noqa: F401


def test_offer_mail_is_written_after_an_admitted_request(django_capture_on_commit_callbacks):
    event, owner, registration = _registered(django_capture_on_commit_callbacks)
    settings_for(event, transfers_allowed=True)

    # As on an events route: the commit hooks run while the request's strict scope is still open.
    with strict_scope(fresh=True, request=True):
        with django_capture_on_commit_callbacks(execute=True):
            offer_transfer(registration, actor=owner, to_email="friend@example.test")

    assert EmailLog.objects.filter(makerspace=event.makerspace, event="ticket_transfer_received").count() == 1


def test_offer_mail_row_is_written_with_the_offer(django_capture_on_commit_callbacks):
    event, owner, registration = _registered(django_capture_on_commit_callbacks)
    settings_for(event, transfers_allowed=True)

    # The process stops, or the space is frozen, right after the commit: no hook runs.
    with django_capture_on_commit_callbacks(execute=False):
        offer_transfer(registration, actor=owner, to_email="friend@example.test")

    assert EmailLog.objects.filter(makerspace=event.makerspace, event="ticket_transfer_received").count() == 1


def test_an_offer_mail_closed_unsent_goes_again_with_a_new_link(django_capture_on_commit_callbacks):
    from apps.events.transfer_resend import NOT_SENT, resend_unsent_offers

    event, owner, registration = _registered(django_capture_on_commit_callbacks)
    settings_for(event, transfers_allowed=True)
    with django_capture_on_commit_callbacks(execute=False):
        transfer, _replayed = offer_transfer_once(registration, actor=owner, to_email="friend@example.test")
    old_digest = transfer.token_digest
    EmailLog.objects.filter(makerspace=event.makerspace, event="ticket_transfer_received").update(
        status="failed", error=NOT_SENT)

    with django_capture_on_commit_callbacks(execute=False):
        assert resend_unsent_offers(event.makerspace) == 1

    transfer.refresh_from_db()
    assert transfer.token_digest != old_digest
    assert EmailLog.objects.filter(makerspace=event.makerspace, event="ticket_transfer_received").count() == 2


def test_an_offer_whose_transfers_were_switched_off_gets_no_new_mail(django_capture_on_commit_callbacks):
    from apps.events.transfer_resend import NOT_SENT, resend_unsent_offers

    event, owner, registration = _registered(django_capture_on_commit_callbacks)
    settings_for(event, transfers_allowed=True)
    with django_capture_on_commit_callbacks(execute=False):
        transfer, _replayed = offer_transfer_once(registration, actor=owner, to_email="friend@example.test")
    EmailLog.objects.filter(makerspace=event.makerspace, event="ticket_transfer_received").update(
        status="failed", error=NOT_SENT)
    settings_for(event, transfers_allowed=False)

    assert resend_unsent_offers(event.makerspace) == 0

    digest = transfer.token_digest
    transfer.refresh_from_db()
    assert transfer.token_digest == digest
    assert EmailLog.objects.filter(makerspace=event.makerspace, event="ticket_transfer_received").count() == 1


def test_an_offer_from_before_a_restore_keeps_its_link(monkeypatch, django_capture_on_commit_callbacks):
    from apps.events import transfer_resend
    from tests.events.test_event_sweeps_after_a_move import _came_now

    event, owner, registration = _registered(django_capture_on_commit_callbacks)
    settings_for(event, transfers_allowed=True)
    with django_capture_on_commit_callbacks(execute=False):
        offer_transfer(registration, actor=owner, to_email="friend@example.test")
    seen = []
    monkeypatch.setattr(transfer_resend, "_closed_unsent", lambda _space, transfer: seen.append(transfer.pk))
    transfer_resend.resend_unsent_offers(event.makerspace)
    assert len(seen) == 1
    _came_now(event.makerspace)
    transfer_resend.resend_unsent_offers(event.makerspace)
    assert len(seen) == 1
