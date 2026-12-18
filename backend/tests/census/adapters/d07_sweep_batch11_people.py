"""Known people, valid presence evidence and immutable quiz revisions."""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d07_sweep_batch06_events import member


MINOR = ("admin-minors", "POST")
GUESTS = ("admin-presence-check-in-guests", "GET")
DISPLAY = ("admin-presence-displays", "POST")
RELATED = ("admin-presence-related", "GET")
QUIZ = ("admin-quiz-version-diff", "GET")
CASES = {MINOR, GUESTS, DISPLAY, RELATED, QUIZ}


def guest_command(world):
    # 1290 sweep: give the search a live pass held by a non-member with a matching display name; backend/apps/presence/views_staff_guests.py:43-68 and backend/apps/makerspaces/guest_pass_issue.py:176-199
    from django.contrib.auth import get_user_model
    from apps.makerspaces.guest_pass_issue import issue_staff_pass

    marker = f"d07-guest-{uuid4().hex[:8]}"
    guest = get_user_model().objects.create_user(username=marker, display_name=marker)
    guest_pass, created = issue_staff_pass(world.actor, world.space, guest)
    assert created
    return {}, None, {"q": marker}, guest_pass


def related_command(world):
    # 1290 sweep: link the live presence read to an actual arrived booking; backend/apps/presence/views_staff_related.py:19-23 and backend/apps/presence/related.py:30-44
    from django.utils import timezone
    from apps.bookings.services import create_booking, update_booking_rules
    from apps.bookings.services_arrival import confirm_arrival, qr_value
    from apps.presence.policy import presets
    from apps.presence.services import staff_check_in
    from tests.census.adapters.d07_sweep_batch04_bookings import new_room

    person = member(world, "present")
    room = update_booking_rules(new_room(world), actor=world.actor, booking_lead_time_minutes=0)
    starts = timezone.now() + timedelta(minutes=10)
    booking = create_booking(room, actor=world.actor, member=person, starts_at=starts,
                             ends_at=starts + timedelta(hours=1))
    booking = confirm_arrival(room, qr_value(booking), actor=world.actor)
    staff_check_in(world.actor, person, world.space, presets(world.space)[0])
    return {"account_id": person.pk}, None, None, booking


def quiz_command(world):
    # 1290 sweep: diff two immutable revisions with a real question edit; backend/apps/forms_quiz/services_quiz.py:53-87,101-107 and views_staff.py:131-140
    from apps.forms_quiz.services_quiz import create_quiz, update_quiz
    from tests.forms_quiz.test_quiz_endpoints import schema

    quiz = create_quiz(world.actor, world.space, title="D07 safety quiz", schema=schema())
    changed = schema()
    question = changed["questions"][0]
    old = question["label"]
    question["label"] = "D07 updated safety question"
    quiz = update_quiz(world.actor, quiz, schema=changed)
    return {"pk": quiz.pk}, None, {"from": 1, "to": 2}, (question["id"], old, question["label"])


def command(case, world):
    if case == MINOR:
        # 1290 sweep: record a connected person with a separate local guardian and no clearance; backend/apps/admin_api/views_community_minors.py:44-64,118-127
        person, guardian = member(world, "minor"), member(world, "guardian")
        return {}, {"user_id": person.pk, "guardian_user_id": guardian.pk, "declared_under_age": True}, None, (person.pk, guardian.pk)
    if case == GUESTS:
        return guest_command(world)
    if case == DISPLAY:
        # 1290 sweep: claim a live six-character code from the real screen registry; backend/apps/presence/display_pairing.py:90-109,143-150 and views_display_admin.py:56-63
        from apps.presence.display_pairing import register

        screen, _secret = register(client_ip="192.0.2.11")
        return {}, {"code": screen.pairing_code, "name": "D07 lobby display"}, None, screen
    if case == RELATED:
        return related_command(world)
    return quiz_command(world)


def assert_control(case, response, witness):
    # 1290 sweep: check live row identity, the recorded declaration and the changed question; backend/apps/presence/views_staff_guests.py:62-68 and backend/apps/forms_quiz/views_staff.py:137-140
    data = response.data
    if case == MINOR:
        assert (data["user_id"], data["guardian_user_id"]) == witness
        assert data["declared_under_age"] is True and data["consent_state"] == "none"
    elif case == GUESTS:
        assert [(row["id"], row["display_name"]) for row in data["results"]] == [
            (witness.holder_id, witness.holder.display_name)]
    elif case == DISPLAY:
        assert (data["id"], data["name"]) == (witness.pk, "D07 lobby display")
    elif case == RELATED:
        assert (data["booking"]["booking_id"], data["booking"]["status"]) == (witness.pk, "confirmed")
    else:
        question_id, old, new = witness
        assert (data["from_revision"], data["to_revision"], data["summary"]["changed"]) == (1, 2, 1)
        assert data["changed"] == [{"id": question_id, "label": new, "fields": {"label": {"from": old, "to": new}}}]
