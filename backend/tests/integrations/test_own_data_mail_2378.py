"""Decision 2378: a message about a person's own data is mailed whatever the space's settings, and `told_at` is a real delivery."""
from types import SimpleNamespace

import pytest

from apps.integrations import notification_resolution as resolution
from apps.integrations.dispatch_policy import email_module_blocks
from apps.integrations.notification_own_data import MAILS, OWN_DATA
from apps.notifications.preferences import mandatory_email

OWN = [(source, event) for source, events in OWN_DATA.items() for event in sorted(events)]
OTHERS = [("membership.term", "renewal_due"), ("bookings.outcome", "erasure_recorded"), ("membership.erasure", "renewal_due")]


@pytest.fixture
def silent_space(monkeypatch):
    """Members e-mail off, the channel and its fallback off, nobody's personal choice in the way."""
    off = SimpleNamespace(enabled=False, personal_enabled=False, email_fallback=False)
    monkeypatch.setattr("apps.integrations.security_purpose.designated", lambda envelope: False)
    monkeypatch.setattr(resolution, "eligible", lambda envelope: True)
    monkeypatch.setattr(resolution, "email_eligible", lambda envelope: envelope.verified)
    monkeypatch.setattr(resolution, "personal_enabled", lambda *args, **kwargs: args[3] not in args[0].opted_out)
    monkeypatch.setattr(resolution, "policy_rows", lambda *args: SimpleNamespace(
        filter=lambda **k: SimpleNamespace(first=lambda: off)))
    monkeypatch.setattr(resolution, "selected_policy", lambda envelope: (["in_app"], False))
    monkeypatch.setattr("apps.integrations.notification_catalog.is_notification_enabled", lambda *args: False)
    monkeypatch.setattr("apps.integrations.reminder_routing.is_single_route", lambda envelope: False)
    return SimpleNamespace(pk=4, opted_out=())


def _channels(space, source, event, verified=True):
    envelope = SimpleNamespace(makerspace=space, recipient_id=9, source_kind=source, event=event, stream="membership",
                               feature="members", audience="requester", timing_policy="immediate", context={}, verified=verified)
    return [target.channel for target in resolution.resolve(envelope)]


@pytest.mark.parametrize("source, event", OWN)
def test_own_data_goes_by_email_past_the_settings(silent_space, source, event):
    assert _channels(silent_space, source, event) == ["email"]
    assert _channels(silent_space, source, event, verified=False) == []
    silent_space.opted_out = ("email",)
    assert _channels(silent_space, source, event) == []  # the person's own choice still counts


@pytest.mark.parametrize("source, event", OTHERS)
def test_no_other_message_gets_past_the_settings(silent_space, source, event):
    assert _channels(silent_space, source, event) == []


def test_the_email_module_lets_only_these_mails_through(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda *args: False)
    space = SimpleNamespace(pk=4)
    assert MAILS == {("membership", event) for _, event in OWN}
    assert not any(email_module_blocks(space, *mail) for mail in MAILS)
    assert email_module_blocks(space, "membership", "renewal_due") and email_module_blocks(space, "bookings", "erasure_recorded")
    assert not any(mandatory_email(*mail) for mail in MAILS)  # they can still be opted out of by the person


@pytest.mark.django_db
@pytest.mark.parametrize("verified", [True, False])
def test_with_untouched_settings_the_queue_says_only_what_really_happened(verified):
    from django.urls import reverse
    from django.utils import timezone

    from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
    from tests.makerspaces.l4_helpers import features_on, member, space_with_manager
    from tests.return_helpers import authenticated_client

    space, manager = space_with_manager("own-mail")
    features_on(space, "erasure")
    person = member("own-mail", space, email="own@example.test", email_verified_at=timezone.now() if verified else None)
    staff = authenticated_client(manager)
    assert staff.post(reverse("admin-member-erasure-record", args=[space.pk, person.user_id]), {"reason": "By letter"},
                      format="json").status_code == 201
    notice = NotificationEnvelope.objects.get(event="erasure_recorded")
    assert [target.channel for target in resolution.resolve(notice)] == (["email"] if verified else [])

    def told():
        return staff.get(reverse("admin-membership-erasure-requests", args=[space.pk])).json()["results"][0]["told_at"]
    NotificationDelivery.objects.filter(envelope=notice).delete()
    assert told() is None  # a stored message is not a delivered one
    if verified:
        leg = NotificationDelivery.objects.create(makerspace=space, envelope=notice, channel="email", target_key="email",
                                                  provider="builtin", state="failed")
        assert told() is None
        NotificationDelivery.objects.filter(pk=leg.pk).update(state="sent", sent_at=timezone.now())
        assert told()
