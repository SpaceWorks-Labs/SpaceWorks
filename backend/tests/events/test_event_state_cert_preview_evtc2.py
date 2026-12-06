"""EVT-GAP-C2: certificate issue-plan sample render and recipient values by event state (published, completed, cancelled).

Both read the planned recipient, the template and the signatories through `issue_plan.sample_context`; neither reads `Event.status`
and neither stores anything, so every state gives the same PDF and the same merge-tag values (decision 1172).
"""
import pytest
from rest_framework.test import APIClient

from apps.events.models_certificates import EventAttendanceCertificate
from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register
from tests.idcards_best.certs.helpers import ended_event

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def _world(slug, status):
    if status == "completed":
        space, event = ended_event(slug)
    else:
        space = make_space(slug)
        event = make_event(space, status=status)
    space.enabled_features = [*space.enabled_features, "events.certificate_designer"]
    space.save(update_fields=("enabled_features",))
    staff = make_staff(space)
    attendee = make_member(space, "evtc2-attendee", display_name="Grace Hopper")
    register(event, attendee, status="attended")
    client = APIClient()
    client.force_authenticate(staff)
    return event, client


@pytest.mark.parametrize("status", ["published", "completed", "cancelled"])
def test_issue_sample_and_recipient_values_apply_in_every_event_state(status):
    event, client = _world(f"evtc2-prev-{status}", status)
    base = f"/api/v1/admin/events/{event.pk}/certificates/issue-plan/"
    plan = client.post(base, {"groups": ["attendance"]}, format="json")
    assert plan.status_code == 200, plan.data
    row = plan.data["recipients"][0]
    subject = {key: row[key] for key in ("subject_kind", "subject_id", "kind")}
    values = client.post(base + "values/", subject, format="json")
    assert values.status_code == 200, values.data
    assert (values.data["values"]["recipient"], values.data["values"]["event"]) == ("Grace Hopper", event.title)
    sample = client.post(base + "sample.pdf", subject, format="json")
    assert sample.status_code == 200, getattr(sample, "data", None)
    assert sample["Content-Type"] == "application/pdf"
    assert sample.content.startswith(b"%PDF")
    assert not EventAttendanceCertificate.objects.filter(event=event).exists()
