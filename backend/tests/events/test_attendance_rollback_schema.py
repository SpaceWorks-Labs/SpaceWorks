from uuid import uuid4

import pytest
from django.db import connection
from django.utils import timezone

from apps.events.models import EventCheckInEvent
from tests.events.checkin_helpers import make_event, make_space, make_staff, register


@pytest.mark.django_db
def test_previous_image_can_insert_attendance_after_checkin_intent_migration():
    space = make_space()
    event = make_event(space)
    registration = register(event)
    staff = make_staff(space)
    operation_id = uuid4()
    now = timezone.now()

    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO events_eventcheckinevent
                (makerspace_id, event_id, registration_id, operation_id, source,
                 attended_at, recorded_at, actor_id, session_id, station_version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NULL, NULL)
            RETURNING id, intent_sha256
            """,
            [space.pk, event.pk, registration.pk, operation_id, "online", now, now, staff.pk],
        )
        attendance_id, intent = cursor.fetchone()

    assert intent == ""
    stored = EventCheckInEvent.objects.get(pk=attendance_id)
    assert (stored.operation_id, stored.registration_id, stored.intent_sha256) == (operation_id, registration.pk, "")
