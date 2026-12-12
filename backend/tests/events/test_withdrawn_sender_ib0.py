"""A sender whose staff standing is gone is refused, not crashed (decision 1204, same family as 1242).

``event_authority.refuse`` raises Http404 for a caller with no staff standing, so the queued-mail prepare hooks
must treat it like any other refusal: the mail is skipped with ``delivery_source_no_longer_eligible`` and nothing
reaches SMTP. Before the fix the 404 escaped ``prepare`` and crashed the delivery.
"""

import pytest
from django.http import Http404
from django.utils import timezone

from apps.accounts.models import User
from apps.events import event_authority
from apps.events.event_permissions import MANAGE_INVITATIONS, MANAGE_REGISTRATIONS
from apps.events.programme.broadcast_test import test_self as send_self_test
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.models import EmailLog
from tests.events.lane_d_helpers import fixture, invite, smtp
from tests.events.programme.communications.test_broadcast_schedule import command, composer, create_preview

pytestmark = pytest.mark.django_db


def _withdraw(actor, space):
    """The same withdrawal test_broadcast_schedule uses: the sender's account is switched off."""
    User.objects.filter(pk=actor.pk).update(is_active=False)
    actor.refresh_from_db()


def _assert_skipped(log, send):
    _deliver(log)
    log.refresh_from_db()
    assert log.status == "skipped" and log.error == "delivery_source_no_longer_eligible"
    send.assert_not_called()


def test_self_test_mail_of_a_withdrawn_sender_is_skipped_not_a_404(monkeypatch):
    space, actor, member, event, registration = fixture(monkeypatch)
    actor.email_verified_at = timezone.now()
    actor.save(update_fields=["email_verified_at"])
    campaign = composer(event, actor)
    preview = create_preview(campaign, actor, command())
    send_self_test(campaign, actor, command(preview_id=preview["preview_id"]))
    log = EmailLog.objects.get(source_kind="events.broadcast_test")
    _withdraw(actor, space)
    with pytest.raises(Http404):  # the escape path: the authority check answers 404 for a withdrawn sender
        event_authority.require(actor, event, MANAGE_REGISTRATIONS)
    _assert_skipped(log, smtp(monkeypatch))


def test_invitation_mail_of_a_withdrawn_sender_is_skipped_not_a_404(monkeypatch):
    space, actor, member, event, registration = fixture(monkeypatch)
    invite(event, actor, ["guest@example.test"])
    log = EmailLog.objects.get(source_kind="event_invitation")
    _withdraw(actor, space)
    with pytest.raises(Http404):
        event_authority.require(actor, event, MANAGE_INVITATIONS)
    _assert_skipped(log, smtp(monkeypatch))


def test_live_self_test_mail_is_delivered_by_the_worker_path(monkeypatch):
    """Control: with a live sender the same delivery path sends (so the skip above is the withdrawal, not a broken path)."""
    space, actor, member, event, registration = fixture(monkeypatch)
    actor.email_verified_at = timezone.now()
    actor.save(update_fields=["email_verified_at"])
    campaign = composer(event, actor)
    preview = create_preview(campaign, actor, command())
    send_self_test(campaign, actor, command(preview_id=preview["preview_id"]))
    log = EmailLog.objects.get(source_kind="events.broadcast_test")
    send = smtp(monkeypatch)
    _deliver(log)
    log.refresh_from_db()
    assert log.status == "sent" and send.call_count == 1


def test_personal_inbox_envelope_of_a_withdrawn_sender_is_ineligible_not_a_404(monkeypatch):
    from datetime import timedelta
    from apps.events.broadcast_channels import personal_source_eligible
    from apps.events.models_broadcasts import EventBroadcast
    from apps.events.programme.broadcast_schedule import release_due, schedule
    from apps.integrations.broadcasts_worker import broadcast_batch
    from apps.integrations.models_contract import NotificationEnvelope
    from tests.events.programme.communications.test_broadcast_schedule import confirm
    space, actor, member, event, registration = fixture(monkeypatch)
    campaign = composer(event, actor)
    campaign = schedule(campaign, actor, confirm(create_preview(campaign, actor, command())))
    EventBroadcast.objects.filter(pk=campaign.pk).update(available_at=timezone.now() - timedelta(seconds=1))
    release_due(campaign.pk)
    broadcast_batch("event_broadcast", campaign.pk)
    envelope = NotificationEnvelope.objects.get(source_kind="events.broadcast", recipient=member)
    _withdraw(actor, space)
    with pytest.raises(Http404):
        event_authority.require(actor, event, MANAGE_REGISTRATIONS)
    assert personal_source_eligible(envelope) is False


class _Never(Exception):
    pass


@pytest.mark.parametrize("module,kind", [
    ("apps.events.programme.broadcast_test", "events.broadcast_test"),
    ("apps.events.services_bulk_invites", "event_invitation"),
])
def test_stubbed_twin_without_the_404_catch_lets_the_withdrawn_sender_escape(monkeypatch, module, kind):
    """Twin of the fix: narrow the catch back to APIException alone and the 404 escapes, proving the tests above bite."""
    import importlib
    space, actor, member, event, registration = fixture(monkeypatch)
    actor.email_verified_at = timezone.now()
    actor.save(update_fields=["email_verified_at"])
    if kind == "event_invitation":
        invite(event, actor, ["guest@example.test"])
    else:
        campaign = composer(event, actor)
        preview = create_preview(campaign, actor, command())
        send_self_test(campaign, actor, command(preview_id=preview["preview_id"]))
    log = EmailLog.objects.get(source_kind=kind)
    _withdraw(actor, space)
    mod = importlib.import_module(module)
    real = Http404
    monkeypatch.setattr(mod, "Http404", _Never, raising=False)
    if kind == "event_invitation":  # the hook imports Http404 locally; stub the import site
        monkeypatch.setattr("django.http.Http404", _Never)
    with pytest.raises(real):
        _deliver(log)
