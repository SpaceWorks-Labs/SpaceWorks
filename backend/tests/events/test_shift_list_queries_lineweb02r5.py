"""Line-web-02-r5 F1: the member shift list loads the viewer's own signup with its shift and event in one
query, and a website snapshot document never carries the read-side timezone_name."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from apps.events import website_projection, website_revisions


def test_a_snapshot_document_drops_timezone_name(monkeypatch):
    projected = {"timezone_name": "Asia/Kolkata", "title": "Open day", "sections": [], "sessions": []}
    monkeypatch.setattr(website_projection, "project_page", lambda *args, **kwargs: dict(projected))
    page = SimpleNamespace(event=object(), series=None, editorial_document=None)
    document = website_revisions.working_document(page)
    assert "timezone_name" not in document
    assert document["title"] == "Open day"


@pytest.mark.django_db
def test_the_member_shift_list_does_not_load_the_event_per_own_signup(settings):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.events.contributions import projections
    from apps.events.contributions.models import EventShift, EventShiftSignup
    from tests.events.programme.contributions.helpers import setup_shift
    space, event, posting, shift, users, roles, _adapter = setup_shift(settings)
    later = EventShift.objects.create(event=event, makerspace=space, posting=posting,
        starts_at=shift.starts_at + timedelta(minutes=30), ends_at=shift.ends_at,
        signup_deadline=shift.signup_deadline, task="Teardown", capacity=1, approval_required=False)
    for row in (shift, later):
        EventShiftSignup.objects.create(event=event, makerspace=space, shift=row,
                                        assignment=roles[0], member=users[0], state="approved")
    rows = list(EventShift.objects.filter(pk__in=[shift.pk, later.pk]).select_related("event").order_by("starts_at"))
    with CaptureQueriesContext(connection) as captured:
        listed = [projections.shift(row, actor=users[0]) for row in rows]
    assert [row["signup"]["shift_task"] for row in listed] == ["Workshop setup", "Teardown"]
    assert all(row["signup"]["timezone_name"] == event.timezone_name for row in listed)
    sql = [query["sql"] for query in captured.captured_queries]
    assert not [q for q in sql if 'FROM "events_event"' in q], sql
    assert not [q for q in sql if 'FROM "events_eventshift"' in q], sql
