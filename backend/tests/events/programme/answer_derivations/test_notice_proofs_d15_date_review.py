"""D15 (decision 626): an event date change asks each answer owner to review once; a closed subject is never asked again."""
from datetime import timedelta

import pytest

from apps.encryption.preparation import prepare_tenants
from apps.events.answer_derivations.lifecycle import date_changed_locked, lock_subject_locked
from apps.events.contracts.subjects import SubjectKind
from apps.events.models_event import Event
from apps.integrations.models_contract import NotificationEnvelope

from .conftest import create_subject, insert, locked, prepare

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_notifications]


def receipts(source):
    return list(NotificationEnvelope.objects.filter(source_kind="events.answer_date", source_id=str(source.pk),
        event="answer_date_review").values_list("event", "recipient_id"))


def move(event, days, revision):
    Event.objects.filter(pk=event.pk).update(starts_at=event.starts_at + timedelta(days=days),
        ends_at=event.ends_at + timedelta(days=days), event_date_revision=revision)


def test_a_date_change_asks_the_owner_once_a_replay_adds_none_and_a_closed_subject_none(age_world, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    owner, _, _, event = age_world
    source, subject = create_subject(age_world, SubjectKind.REGISTRATION)
    insert(age_world, subject, prepare(age_world, subject))
    assert receipts(source) == []
    move(event, 366, 8)
    for _ in range(2):  # the second pass is a replay of the same event date revision
        with prepare_tenants([event.makerspace_id]), locked(age_world, subject) as locks:
            assert date_changed_locked(event_id=event.pk, actor_id=owner.pk, locks=locks) == (owner.pk,)
    assert receipts(source) == [("answer_date_review", owner.pk)]
    with locked(age_world, subject) as locks:
        lock_subject_locked(actor_id=owner.pk, subject=subject, locks=locks, closing=True)
    move(event, 366, 9)
    with prepare_tenants([event.makerspace_id]), locked(age_world, subject) as locks:
        assert date_changed_locked(event_id=event.pk, actor_id=owner.pk, locks=locks) == ()
    assert receipts(source) == [("answer_date_review", owner.pk)]
