"""A series stores one notice job per created date with the bookings, and sends them after the commit."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.bookings.models import Booking
from apps.bookings.services_recurrence import create_recurring_bookings
from apps.integrations import fanout_jobs
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_tasks import sweep_notification_outbox
from tests.bookings.test_series_lock_hold import _series_room

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]
NOTICE = "apps.bookings.notifications.notify_booking_status"


def _series(settings, monkeypatch, *, fails=None):
    staff, room, member = _series_room(settings)
    sent = []

    def send(booking, event):
        if fails == len(sent):
            sent.append(None)
            raise RuntimeError("mail server gone")
        sent.append((booking.pk, event))

    monkeypatch.setitem(fanout_jobs.REGISTRY, NOTICE, send)
    start = timezone.now() + timedelta(days=2)
    Booking.objects.create(space=room, name="Earlier", email="earlier@example.test", status="confirmed",
                           starts_at=start + timedelta(weeks=1), ends_at=start + timedelta(weeks=1, hours=1))

    def book():
        rows = create_recurring_bookings(room, actor=staff, member=member, count=4,
                                         starts_at=start, ends_at=start + timedelta(hours=1))
        booked = [row["booking_id"] for row in rows if row["booking_id"]]
        assert len(booked) == 3  # the second week is taken
        return booked

    return book, sent


def _jobs():
    return NotificationEnvelope.objects.filter(dedup_key__startswith=f"fanout:{NOTICE}:").order_by("pk")


def test_each_created_date_has_its_job_before_anything_is_sent(settings, monkeypatch):
    book, sent = _series(settings, monkeypatch)
    booked = book()  # the after-commit callbacks never run, as when the process dies
    assert [int(job.subject_id) for job in _jobs()] == booked
    assert all(job.processed_at is None for job in _jobs()) and sent == []


def test_the_sweeper_sends_each_stored_notice_once(settings, monkeypatch, django_capture_on_commit_callbacks):
    book, sent = _series(settings, monkeypatch)
    booked = book()
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            sweep_notification_outbox()
    assert sorted(sent) == [(pk, "created") for pk in booked]
    assert all(job.processed_at for job in _jobs())


def test_a_notice_that_fails_stops_nothing_and_stays_for_a_retry(settings, monkeypatch,
                                                                 django_capture_on_commit_callbacks):
    book, sent = _series(settings, monkeypatch, fails=1)
    with django_capture_on_commit_callbacks(execute=True):
        booked = book()
    assert sent == [(booked[0], "created"), None, (booked[2], "created")]
    left = [job for job in _jobs() if job.processed_at is None]
    assert [(int(job.subject_id), job.context["fanout"]["state"]) for job in left] == [(booked[1], "failed")]
