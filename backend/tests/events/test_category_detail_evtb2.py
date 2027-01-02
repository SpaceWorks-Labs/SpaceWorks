"""EVT-GAP-B2: the event-category detail routes (PATCH rename, DELETE) with their only state, "referenced by events".

A category is a makerspace-level taxonomy row with no lifecycle of its own, so it has no live or closed state; what the
routes read is whether an event uses it. An unused category renames and deletes (audited); a category an event uses,
whatever that event's own status (published or cancelled), is never deleted (409 `category_referenced`, row kept) but still
renames. A category of another makerspace is the same 404 `not_found` as a missing id.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import Event, EventCategory
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.ticketing_helpers import open_event

pytestmark = pytest.mark.django_db


def _world(slug):
    space = l6_space(slug)
    category = EventCategory.objects.create(makerspace=space, name="Talks", slug="talks")
    return space, client_for(make_staff(space)), category


def _url(space, pk):
    return reverse("admin-event-category-detail", kwargs={"makerspace_id": space.pk, "pk": pk})


def test_an_unused_category_renames_and_deletes():
    space, client, category = _world("evtb2-cat-free")
    renamed = client.patch(_url(space, category.pk), {"name": "Lectures"}, format="json")
    assert renamed.status_code == 200 and renamed.data["name"] == "Lectures", renamed.data
    assert AuditLog.objects.filter(makerspace=space, action="event.category_updated").count() == 1
    assert client.delete(_url(space, category.pk)).status_code == 204
    assert not EventCategory.objects.filter(pk=category.pk).exists()
    assert AuditLog.objects.filter(makerspace=space, action="event.category_deleted").count() == 1


@pytest.mark.parametrize("status", ["published", "cancelled"])
def test_a_category_an_event_uses_renames_but_is_never_deleted(status):
    space, client, category = _world("evtb2-cat-used-" + status)
    event = open_event(space)
    Event.objects.filter(pk=event.pk).update(category=category, status=status)
    refused = client.delete(_url(space, category.pk))
    assert (refused.status_code, refused.data["code"]) == (409, "category_referenced"), refused.data
    assert EventCategory.objects.filter(pk=category.pk).exists()
    renamed = client.patch(_url(space, category.pk), {"name": "Lectures"}, format="json")
    assert renamed.status_code == 200 and EventCategory.objects.get(pk=category.pk).name == "Lectures"
    assert Event.objects.get(pk=event.pk).category_id == category.pk


def test_a_foreign_category_answers_exactly_like_a_missing_id():
    space, _client, category = _world("evtb2-cat-home")
    foreign_space = l6_space("evtb2-cat-foreign")
    foreign = client_for(make_staff(foreign_space, "foreign"))
    real = foreign.delete(_url(foreign_space, category.pk))
    missing = foreign.delete(_url(foreign_space, 999999991))
    assert (real.status_code, real.data["code"]) == (missing.status_code, missing.data["code"]) == (404, "not_found")
    assert str(real.data["detail"]) == str(missing.data["detail"])
    assert EventCategory.objects.filter(pk=category.pk).exists()
