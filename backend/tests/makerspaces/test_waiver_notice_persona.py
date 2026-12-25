"""persona-fx-membership F6: publishing a new waiver queues one notice per active member."""
from types import SimpleNamespace

import pytest
from contextlib import nullcontext

from rest_framework.exceptions import APIException

from apps.makerspaces import notifications_p2_members as notices, tasks_membership, waiver_services
from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
from tests.return_helpers import make_space, make_user


def test_a_broker_that_is_down_never_breaks_a_publish(monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("no broker")

    monkeypatch.setattr("apps.operations.durable_dispatch.resident_delivery", lambda: True)
    monkeypatch.setattr(tasks_membership.notify_waiver_published_task, "apply_async", refuse)
    waiver_services._announce(1)


def test_the_notice_links_to_the_waiver(monkeypatch):
    from apps.makerspaces import notifications_p2_members_bodies as bodies

    monkeypatch.setattr(bodies, "local_link", lambda space, name: "/member")
    monkeypatch.setattr(bodies, "body", lambda subject, text, link: {"subject": subject, "link": link})
    row = SimpleNamespace(makerspace=SimpleNamespace(name="Lab"))
    assert bodies.member_body(row, "waiver_published", "requester")["link"] == "/member#current-waiver"


@pytest.mark.django_db(transaction=True)
def test_publishing_tells_each_active_member_once(monkeypatch):
    monkeypatch.setattr("apps.operations.durable_dispatch.resident_delivery", lambda: True)
    told = []
    monkeypatch.setattr(notices, "notify_member", lambda row, event, **kwargs: told.append((row.user.username, event)))
    monkeypatch.setattr(tasks_membership.notify_waiver_published_task, "apply_async",
                        lambda args, **kwargs: tasks_membership.notify_waiver_published_task(*args))
    space = make_space("waiver-notice")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership"})
    space.save()
    role = MakerspaceRole.objects.get(makerspace=space, slug="member")
    for name, status in (("here", "active"), ("gone", "revoked")):
        MakerspaceMembership.objects.create(makerspace=space, user=make_user(f"wn-{name}", access_status="active"),
                                            assigned_role=role, role="custom", status=status)
    waiver_services.publish_waiver(make_user("wn-boss", access_status="active"), space, "New text", "2")
    assert told == [("wn-here", "waiver_published")]


def test_a_reminder_needs_no_text():
    from apps.makerspaces.serializers_memberships import WaiverPublishSerializer

    assert WaiverPublishSerializer(data={"remind": True}).is_valid()
    assert not WaiverPublishSerializer(data={}).is_valid()


@pytest.mark.parametrize("recently", [False, True])
def test_the_space_is_reminded_at_most_once_a_day(monkeypatch, recently):
    waiver = SimpleNamespace(pk=5, version="2")
    query = lambda result: SimpleNamespace(filter=lambda **kwargs: SimpleNamespace(
        first=lambda: result, exists=lambda: result))
    sent = []
    monkeypatch.setattr(waiver_services.transaction, "atomic", nullcontext)
    monkeypatch.setattr(waiver_services.transaction, "on_commit", lambda call: call())
    monkeypatch.setattr(waiver_services, "lock_makerspace", lambda pk, **kwargs: SimpleNamespace(pk=pk))
    monkeypatch.setattr(waiver_services, "MakerspaceWaiver", SimpleNamespace(objects=query(waiver)))
    monkeypatch.setattr(waiver_services, "AuditLog", SimpleNamespace(objects=query(recently)))
    monkeypatch.setattr(waiver_services.audit, "record", lambda *args, **kwargs: SimpleNamespace(pk=9))
    monkeypatch.setattr(waiver_services, "_announce", lambda *args: sent.append(args))

    if recently:
        with pytest.raises(APIException) as refused:
            waiver_services.remind_unsigned(None, SimpleNamespace(pk=3))
        assert refused.value.status_code == 429 and sent == []
    else:
        assert waiver_services.remind_unsigned(None, SimpleNamespace(pk=3)) is waiver
        assert sent == [(3, 9)]
