"""Who reads a sensitive registration answer, and what each look leaves behind (decision 2329)."""
import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from tests.events.checkin_helpers import client_for, make_member, make_space, make_staff
from tests.events.test_registration_answer_edit_v2 import _body, encryption_on, world  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_audit]
ACTION = "event.registration.private_answers_viewed"


def _roster(client, event):
    listed = client.get(reverse("admin-event-registration-list", args=[event.pk]))
    assert listed.status_code == 200, listed.data
    return listed.data["results"][0], str(listed.data)


def test_finance_staff_read_one_registration_and_the_look_is_audited(world):  # noqa: F811
    space, event, _member, row = world
    staff = make_staff(space, "private-finance")
    assert rbac.can(staff, rbac.Action.VIEW_FINANCE, space.pk)
    client = authenticated_client(staff)
    listed, text = _roster(client, event)
    assert listed["private_answers"] == "readable" and "Nuts" not in text
    answer = client.get(reverse("admin-event-registration-private-answers", args=[row.pk]))
    assert answer.status_code == 200, answer.data
    assert [(item["id"], item["value"]) for item in answer.data["answers"]] == [("allergy", "Nuts")]
    assert answer["Cache-Control"] == "private, no-store"
    look = AuditLog.objects.get(action=ACTION, target_id=str(row.pk))
    assert look.actor_id == staff.pk and "Nuts" not in str(look.meta)


def test_staff_without_finance_a_stranger_and_the_member_never_read_it(world, monkeypatch):  # noqa: F811
    space, event, member, row = world
    url = reverse("admin-event-registration-private-answers", args=[row.pk])
    assert authenticated_client(make_staff(make_space("private-elsewhere"), "private-stranger")).get(url).status_code == 404
    assert authenticated_client(make_member(space, "private-other")).get(url).status_code == 404
    client, can = authenticated_client(make_staff(space, "private-events")), rbac.can
    monkeypatch.setattr(rbac, "can", lambda actor, action, *args, **kwargs: (
        action != rbac.Action.VIEW_FINANCE and can(actor, action, *args, **kwargs)))
    listed, text = _roster(client, event)
    assert listed["private_answers"] == "stored" and "Nuts" not in text
    refused = client.get(url)
    assert (refused.status_code, refused.data["code"]) == (403, "finance_required")
    assert not AuditLog.objects.filter(action=ACTION).exists()


def test_the_reply_to_a_staff_edit_never_quotes_a_private_answer(world):  # noqa: F811
    space, _event, _member, row = world
    saved = client_for(make_staff(space, "private-editor")).patch(
        reverse("admin-event-registration-answers", args=[row.pk]), _body({"team": "River otters"}), format="json")
    assert saved.status_code == 200 and "Nuts" not in str(saved.data) and "River otters" in str(saved.data)
