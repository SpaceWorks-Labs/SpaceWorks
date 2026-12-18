"""591(g): owner metadata protects peers even in the same event and tenant."""
import pytest

from apps.encryption.events_admission import EventsAdmissionRequired, issue_grant, strict_scope
from apps.events.models import Event, EventOrder, EventOrderSeat, EventRegistration
from apps.events.models_participation import EventAttendanceReply
from apps.events.staged_forms.response_models import StageFormResponse

pytestmark = pytest.mark.area_events


def private_row(kind, owner):
    event = Event(pk=11, makerspace_id=7)
    registration = EventRegistration(pk=owner + 50, event=event, member_id=owner)
    if kind == "stage":
        return StageFormResponse(pk=owner, event=event, owner_member_id=owner, answers_snapshot="private"), "answers_snapshot"
    if kind == "order":
        order = EventOrder(pk=owner + 70, event=event, makerspace_id=7, buyer_id=owner)
        return EventOrderSeat(pk=owner, event=event, makerspace_id=7, order=order,
                              attendee_email="private@example.test"), "attendee_email"
    return EventAttendanceReply(pk=owner, event=event, makerspace_id=7,
                                 registration=registration, note="private"), "note"


@pytest.mark.parametrize("kind", ["stage", "order", "attendance"])
@pytest.mark.parametrize("cached", [False, True], ids=["plain", "cached"])
def test_owner_grant_refuses_a_peer_row_before_plaintext_or_cache_access(kind, cached, settings):
    settings.PII_ENCRYPTION_ENABLED = cached
    own, field = private_row(kind, 23)
    peer, _ = private_row(kind, 24)
    if cached:
        own.__dict__["_pii_plain_values"] = {field: "cached owner"}
        peer.__dict__["_pii_plain_values"] = {field: "cached peer"}
    with strict_scope():
        issue_grant(event_ids=(11,), tenant_ids=(7,), account_ids=(23,), subject=("owner", 23),
                    capabilities=("events",), members=(23,))
        assert getattr(own, field) == ("cached owner" if cached else (
            "private@example.test" if kind == "order" else "private"))
        with pytest.raises(EventsAdmissionRequired) as caught:
            getattr(peer, field)
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
