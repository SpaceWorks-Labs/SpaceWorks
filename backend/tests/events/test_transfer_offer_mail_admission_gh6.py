"""The offer mail is written although the command's admission ends before the commit (gh6)."""
from apps.encryption.events_admission import strict_scope
from apps.events.transfers import offer_transfer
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
