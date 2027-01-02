"""Publishing new guardian terms queues one durable ask per named guardian in the same transaction, so a run that
breaks off midway leaves nobody unasked: the failed job is retried on its own and each guardian is asked once."""
import pytest
from django.utils import timezone

from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_tasks import sweep_notification_outbox
from apps.makerspaces import minors, notifications_guardian as guardian
from apps.makerspaces.models import GuardianConsentTerms
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_minors_consent import _record, _setup

pytestmark = pytest.mark.django_db(transaction=True)


def _three_guardians(slug):
    space, staff, child = _setup(slug)
    children = [child, user(f"{slug}-child2"), user(f"{slug}-child3")]
    guardians = [user(f"{slug}-guardian{n}") for n in (1, 2, 3)]
    for kid, adult in zip(children, guardians):
        _record(space, staff, kid, guardian_user=adult)
    return space, staff, guardians


def _asks(guardians):
    return [NotificationEnvelope.objects.filter(recipient=g, source_kind=guardian.KIND,
                                                event=guardian.EVENT).count() for g in guardians]


def test_a_failure_at_the_second_guardian_still_asks_all_three_exactly_once(monkeypatch):
    space, staff, guardians = _three_guardians("gta-three")
    before = _asks(guardians)
    send, calls = guardian.fanout, []

    def fails_once_at_the_second(**kwargs):
        calls.append(kwargs["owner"].pk)
        if len(calls) == 2:
            raise RuntimeError("broke off")
        return send(**kwargs)

    monkeypatch.setattr(guardian, "fanout", fails_once_at_the_second)
    minors.publish_terms(staff, space, "New text.", "v2")

    assert calls == [g.pk for g in guardians]  # the failure did not stop the third
    assert _asks(guardians) == [before[0] + 1, before[1], before[2] + 1]

    NotificationEnvelope.objects.filter(makerspace=space, processed_at=None).update(available_at=timezone.now())
    sweep_notification_outbox()
    sweep_notification_outbox()

    assert _asks(guardians) == [n + 1 for n in before]
    assert calls.count(guardians[1].pk) == 2 and len(calls) == 4


def test_a_publish_that_cannot_queue_an_ask_keeps_the_old_terms(monkeypatch):
    space, staff, guardians = _three_guardians("gta-queue")
    before = _asks(guardians)
    enqueue, calls = guardian.enqueue_job, []

    def fails_at_the_second(*args, **kwargs):
        calls.append(args)
        if len(calls) == 2:
            raise RuntimeError("no queue")
        return enqueue(*args, **kwargs)

    monkeypatch.setattr(guardian, "enqueue_job", fails_at_the_second)
    with pytest.raises(RuntimeError):
        minors.publish_terms(staff, space, "New text.", "v2")

    assert list(GuardianConsentTerms.objects.filter(makerspace=space)
                .values_list("version", "is_active")) == [("v1", True)]
    assert _asks(guardians) == before
