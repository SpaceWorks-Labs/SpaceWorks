"""Who reads the sensitive answers of a booking and of a membership application, and what a look leaves behind
(decision 2329, api-contract-r4 F1)."""
import json
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.bookings.answer_disclosure import stored_form_answers
from apps.bookings.models import BookableSpace, Booking
from apps.forms_schema.validation import validate_answers
from apps.makerspaces.models import MembershipRequest
from tests.answer_contracts.test_private_answers_elsewhere import FORM, GIVEN, PRIVATE_WORDS
from tests.events.checkin_helpers import client_for, make_member, make_space, make_staff
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings, pytest.mark.area_audit]


def _booking(space, member):
    room = BookableSpace.objects.create(makerspace=space, name="Room", custom_form=FORM)
    start = timezone.now() + timedelta(days=2)
    row = Booking.objects.create(space=room, member=member, name="Asha", email="asha@example.test", status="confirmed",
                                 starts_at=start, ends_at=start + timedelta(hours=1),
                                 custom_answers=stored_form_answers(FORM, GIVEN))
    return row, reverse("admin-booking-private-answers", args=[row.pk]), "booking.private_answers_viewed"


def _application(space, member):
    row = MembershipRequest.objects.create(makerspace=space, user=member, kind="request", state="requested",
                                           application_schema=FORM, application_answers=json.dumps(validate_answers(FORM, GIVEN)))
    return row, reverse("admin-membership-request-private-answers", args=[row.pk]), "membership.private_answers_viewed"


@pytest.mark.parametrize("make", [_booking, _application])
def test_finance_staff_read_one_record_and_the_look_is_audited(make):
    space = make_space("private-elsewhere")
    staff = make_staff(space, "private-finance")
    row, url, action = make(space, make_member(space, "private-owner"))
    answer = authenticated_client(staff).get(url)
    assert answer.status_code == 200, answer.data
    assert [(item["id"], item["display_labels"]) for item in answer.data["answers"]] == [("access", ["Ramp"])]
    assert answer["Cache-Control"] == "private, no-store"
    look = AuditLog.objects.get(action=action, target_id=str(row.pk))
    assert look.actor_id == staff.pk and look.meta == {"count": 1}


@pytest.mark.parametrize("make", [_booking, _application])
def test_a_stranger_a_member_and_staff_without_finance_are_refused(make, monkeypatch):
    space = make_space("private-elsewhere")
    owner = make_member(space, "private-owner")
    _row, url, action = make(space, owner)
    assert authenticated_client(make_staff(make_space("private-away"), "private-stranger")).get(url).status_code == 404
    assert authenticated_client(owner).get(url).status_code == 404
    staff, can = authenticated_client(make_staff(space, "private-desk")), rbac.can
    monkeypatch.setattr(rbac, "can", lambda actor, wanted, *args, **kwargs: (
        wanted != rbac.Action.VIEW_FINANCE and can(actor, wanted, *args, **kwargs)))
    refused = staff.get(url)
    assert (refused.status_code, refused.data["code"]) == (403, "finance_required")
    assert not AuditLog.objects.filter(action=action).exists()


def test_the_staff_list_names_them_only():
    space = make_space("private-elsewhere")
    row, _url, _action = _booking(space, make_member(space, "private-owner"))
    listed = client_for(make_staff(space, "private-desk")).get(reverse("admin-space-booking-list", args=[row.space_id]))
    assert listed.status_code == 200, listed.data
    text = json.dumps(listed.data, default=str)
    assert "Access needs" in text and not any(word in text for word in PRIVATE_WORDS)


@pytest.mark.parametrize("private", [True, False])
@pytest.mark.parametrize("after", [None, {"type": "number", "required": True}])
def test_a_staff_edit_keeps_an_answer_the_form_no_longer_takes(private, after):
    """Decision 2479: staff neither saw nor cleared it, and it stays with the readers it had."""
    from apps.bookings.answer_disclosure import edited_answers, listed_answers, sensitive_answers
    first = {"id": "team", "type": "short_text", "label": "Team", "required": True}
    note = {"id": "note", "type": "short_text", "label": "Note", "required": False}
    marks = {"sensitive": True, "disclosure": {"organizer": False, "reviewer": False, "judge": False}} if private else {}
    def form(*questions):
        from apps.forms_schema.validation import validate_form_schema
        return validate_form_schema({"schema_version": 2, "form_id": "room", "revision": 1, "questions": list(questions)})
    old = form(first, {**note, **marks})
    new = form(first, *([{**note, **marks, **after}] if after else []))
    booking = Booking(space=BookableSpace(name="Room", custom_form=new),
                      custom_answers=stored_form_answers(old, {"team": "Otters", "note": "Nuts"}))
    seen = listed_answers(booking)["answers"][1], sensitive_answers(booking)
    for name in ("New", "Newer"):
        booking.custom_answers = edited_answers(new, booking, {"team": name})
        assert [row["value"] for row in booking.custom_answers["answers"]] == [name, "Nuts"]
        assert (listed_answers(booking)["answers"][1], sensitive_answers(booking)) == seen
    assert bool(seen[1]) is private
    booking.custom_answers = edited_answers(None, booking, {})  # the whole form was taken away
    assert booking.custom_answers["answers"][-1]["value"] == "Nuts" and ("Nuts" in str(listed_answers(booking))) is not private
