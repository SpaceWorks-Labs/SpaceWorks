"""persona-fx-setup-r3 F4 F5: a message about a person's own data reaches them whatever recipients the space chose."""
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.integrations import notification_resolution as resolution
from apps.integrations import recipients, recipients_owners
from apps.operations import notifications_p2

OWN = [("membership.data_export", "data_export_ready"), ("membership.erasure", "erasure_recorded"),
       ("membership.erasure", "erasure_approved"), ("membership.erasure", "erasure_rejected")]
OTHER = ("membership.term", "renewal_due")


@pytest.fixture
def space(monkeypatch):
    """A space that chose who hears about the event, and did not choose the person it is about."""
    monkeypatch.setattr(recipients, "has_selection", lambda *args: True)
    monkeypatch.setattr(recipients, "requester_selected", lambda *args: False)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda space, **_more: True)
    return SimpleNamespace(pk=4, refresh_from_db=lambda: None)


@pytest.mark.parametrize("source, event, told", [*((*row, [9]) for row in OWN), (*OTHER, [])])
def test_the_choice_of_recipients_does_not_silence_it(monkeypatch, space, source, event, told):
    sent = []
    monkeypatch.setattr("apps.integrations.notification_projection.addressed_context", lambda *args: {})
    monkeypatch.setattr(notifications_p2, "in_locale", lambda *args, **kwargs: None)
    monkeypatch.setattr(notifications_p2, "User", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **k: SimpleNamespace(exclude=lambda **k: SimpleNamespace(order_by=lambda *a: [])))))
    monkeypatch.setattr(notifications_p2, "emit", lambda **values: sent.append(values["recipient"].pk))
    notifications_p2.fanout(row=SimpleNamespace(pk=1), space=space, feature="members", stream="membership", event=event,
                            source_kind=source, revision="r", owner=SimpleNamespace(pk=9), owner_body={}, staff=False)
    assert sent == told


@pytest.mark.parametrize("source, event, sent", [*((*row, True) for row in OWN), (*OTHER, False)])
def test_it_is_still_sent_after_the_membership_ended(monkeypatch, space, source, event, sent):
    monkeypatch.setattr("apps.integrations.security_purpose.designated", lambda envelope: False)
    monkeypatch.setattr(recipients_owners, "eligible_owner", lambda *args: False)
    monkeypatch.setattr(recipients_owners, "owner_accounts", lambda: SimpleNamespace(
        filter=lambda **k: SimpleNamespace(exists=lambda: True)))
    monkeypatch.setattr(resolution, "source_eligible", lambda envelope: True)
    monkeypatch.setattr(recipients, "feature_available", lambda *args, **kwargs: True)
    envelope = SimpleNamespace(recipient_id=9, makerspace=space, source_kind=source, event=event, stream="membership",
                               feature="members", audience="requester", scope={}, refresh_from_db=lambda: None)
    assert resolution.eligible(envelope) is sent


@pytest.mark.django_db
def test_a_recorded_request_tells_the_member_once_and_can_be_withdrawn():
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.makerspaces.models import MakerspaceMembership
    from tests.makerspaces.l4_helpers import features_on, member, space_with_manager
    from tests.return_helpers import authenticated_client

    row, manager = space_with_manager("er-recorded")
    features_on(row, "erasure")
    membership = member("er-recorded", row)
    staff = authenticated_client(manager)
    recorded = staff.post(reverse("admin-member-erasure-record", args=[row.pk, membership.user_id]),
                          {"reason": "By e-mail"}, format="json")
    assert recorded.status_code == 201, recorded.content
    notices = NotificationEnvelope.objects.filter(event="erasure_recorded")
    assert [notice.recipient_id for notice in notices] == [membership.user_id]
    queue = staff.get(reverse("admin-membership-erasure-requests", args=[row.pk])).json()["results"][0]
    assert queue["recorded_by"] == (manager.display_name or manager.username)  # `told_at`: test_own_data_mail_2378
    # Somebody whose membership ended meanwhile can still say no.
    MakerspaceMembership.objects.filter(pk=membership.pk).update(status="revoked")
    withdraw = reverse("member-erasure-request-withdraw", args=[row.pk, queue["id"]])
    assert authenticated_client(membership.user).post(withdraw).json()["status"] == "withdrawn"
    approve = reverse("admin-membership-erasure-approve", args=[queue["id"]])
    assert staff.post(approve, {}, format="json").status_code == 400
