"""persona-fx-membership F6: publishing a new waiver queues one notice per active member."""
from types import SimpleNamespace

import pytest
from contextlib import contextmanager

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

    monkeypatch.setattr(bodies, "local_link", lambda space, name, *_rest: "/member")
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


def press(monkeypatch, *, recently=False, unsigned=12, queue=None, resident=True):
    """One press of "Remind unsigned"; returns what was sent and what was audited."""
    waiver = SimpleNamespace(pk=5, version="2")
    query = lambda result: SimpleNamespace(filter=lambda **kwargs: SimpleNamespace(
        first=lambda: result, exists=lambda: result))
    sent, audited = [], []

    @contextmanager
    def atomic():  # as the database does: a refusal takes the entry back
        try:
            yield
        except Exception:
            audited.clear()
            raise

    monkeypatch.setattr(waiver_services.transaction, "atomic", atomic)
    monkeypatch.setattr(waiver_services.transaction, "on_commit", lambda call: call())
    monkeypatch.setattr(waiver_services, "lock_makerspace", lambda pk, **kwargs: SimpleNamespace(pk=pk))
    monkeypatch.setattr(waiver_services, "MakerspaceWaiver", SimpleNamespace(objects=query(waiver)))
    monkeypatch.setattr(waiver_services, "AuditLog", SimpleNamespace(objects=query(recently)))
    monkeypatch.setattr(waiver_services, "unsigned_members", lambda *ids: SimpleNamespace(count=lambda: unsigned))
    monkeypatch.setattr(waiver_services.audit, "record", lambda actor, action, **kwargs: audited.append(action) or SimpleNamespace(pk=9))
    monkeypatch.setattr("apps.operations.durable_dispatch.resident_delivery", lambda: resident)
    monkeypatch.setattr(tasks_membership.notify_waiver_published_task, "apply_async",
                        queue or (lambda args, **kwargs: sent.append(args)))
    monkeypatch.setattr(waiver_services, "_announce", lambda *args: sent.append(args))
    try:
        return waiver_services.remind_unsigned(None, SimpleNamespace(pk=3)), sent, audited
    except APIException as refused:
        return refused, sent, audited


@pytest.mark.parametrize("resident", [True, False])
def test_a_reminder_answers_how_many_are_told(monkeypatch, resident):
    (waiver, count), sent, audited = press(monkeypatch, resident=resident)
    assert (waiver.pk, count) == (5, 12)
    assert sent == [(3, 9)] and audited == ["makerspace.waiver_reminded"]


def test_the_space_is_reminded_at_most_once_a_day(monkeypatch):
    refused, sent, audited = press(monkeypatch, recently=True)
    assert refused.status_code == 429 and sent == [] and audited == []


def test_nobody_left_to_remind_is_said_and_starts_no_day(monkeypatch):
    """persona-fx-membership-r2 F5."""
    refused, sent, audited = press(monkeypatch, unsigned=0)
    assert refused.status_code == 400 and refused.detail["code"] == "waiver_everyone_accepted"
    assert sent == [] and audited == []


def test_a_dead_queue_is_said_and_the_press_does_not_count(monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("no broker")

    refused, sent, audited = press(monkeypatch, queue=refuse)
    assert refused.status_code == 503 and refused.detail["code"] == "waiver_reminder_not_queued"
    assert audited == []
