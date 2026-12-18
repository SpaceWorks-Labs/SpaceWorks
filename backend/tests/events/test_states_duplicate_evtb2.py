"""EVT-GAP-B2 states cell for POST /events/<pk>/duplicate/ (decisions 1123, 1150, 1172).

`services_clone._duplicate_fenced` reads authority, quota and the source's content, never `Event.status`, so a published, a
cancelled and a completed event all copy into a fresh DRAFT titled "<title> (copy)" with the actor as creator and one
`event.duplicated` audit row; the source keeps its status and is not changed. Live proof of the same body:
test_duplicate_authority.py::test_tenant_manager_can_duplicate_and_read_the_audited_draft.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import Event
from tests.events.test_duplicate_authority import setup_event
from tests.fixed_roles.helpers import assign_builtin_roles

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_an_event_is_duplicated_into_a_draft_in_every_state(status):
    tenant, actor, event, client = setup_event(staff=True)
    assign_builtin_roles(actor, tenant, "event_manager")
    Event.objects.filter(pk=event.pk).update(status=status)
    response = client.post(reverse("admin-event-duplicate", args=[event.pk]), {}, format="json")
    assert response.status_code == 201, response.data
    clone = Event.objects.get(pk=response.data["id"])
    assert (clone.status, clone.title, clone.created_by_id, clone.makerspace_id) == (
        Event.Status.DRAFT, "Original (copy)", actor.pk, tenant.pk)
    assert Event.objects.get(pk=event.pk).status == status and Event.objects.filter(makerspace=tenant).count() == 2
    assert AuditLog.objects.filter(makerspace=tenant, action="event.duplicated").count() == 1
