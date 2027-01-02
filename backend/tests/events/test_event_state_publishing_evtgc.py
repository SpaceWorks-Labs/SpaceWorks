"""EVT-GAP-C: the programme publishing panel by event state (decision 1172).

A published event takes the patch (exact fields, one `event.publishing_changed` audit row). A cancelled or completed event is
TERMINAL: `save_publishing` refuses 409 `invalid_transition` ("Terminal events cannot be updated.") and nothing changes.
Live proof of the validation rule: `test_discoverability.py`.
"""
import pytest

from apps.audit.models import AuditLog
from tests.events.test_discoverability import fixture, publishing

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def test_publishing_patch_applies_on_a_published_event():
    _space, staff, listed, _hidden = fixture()
    response = publishing(staff, listed, listing="unlisted", page_state="offline")
    assert response.status_code == 200, response.data
    assert (response.data["listing"], response.data["page_state"]) == ("unlisted", "offline")
    row = AuditLog.objects.get(action="event.publishing_changed", target_id=str(listed.pk))
    assert row.meta["changed_fields"] == ["listing", "page_state"]


@pytest.mark.parametrize("status", ["cancelled", "completed"])
def test_publishing_patch_is_refused_on_a_terminal_event_and_changes_nothing(status):
    _space, staff, listed, _hidden = fixture()
    listed.status = status
    listed.save(update_fields=["status"])
    response = publishing(staff, listed, listing="unlisted", page_state="offline")
    assert (response.status_code, response.data["code"]) == (409, "invalid_transition"), response.data
    listed.refresh_from_db()
    assert (listed.listing, listed.page_state) == ("listed", "live")
    assert not AuditLog.objects.filter(action="event.publishing_changed", target_id=str(listed.pk)).exists()
