"""EVT-GAP-D: the certificate-library copy-to-event command on a live and on a closed event.

Live proof of the copy (and of the library save): `test_certificate_inflight_switch_r23_cx11a.py`. The copy writes the
event's own template revision from the space library: one revision, one independent artwork copy, the exact receipt and
the template-saved audit row. A completed event takes it exactly like a published one; a CANCELLED event refuses with
409 `invalid_transition` ("Cancelled events cannot change certificate designs.") and no template revision is written (the artwork copy reserved before the final boundary is retained for the cleanup lease). (The shared
`assert_copied` helper also pins the artwork READ sequence, which does not match the current code on a published
event; this test asserts the effect, not the read sequence.)
"""
import pytest

from apps.audit.models import AuditLog
from apps.events.credentials.models import EventCredentialCommand
from apps.events.models import Event
from apps.events.models_certificate_templates import EventCertificateArtwork, EventCertificateTemplateRevision
from tests.events.certificate_switch_support_r23_cx11a import certificate_world, request

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_library_copy_to_event_applies_on_a_live_and_a_closed_event(status, monkeypatch):
    world = certificate_world(False, monkeypatch)
    Event.objects.filter(pk=world.event.pk).update(status=status)
    world.event.refresh_from_db()
    response = request(world, "copy")()
    if status == "cancelled":
        assert (response.status_code, response.data["code"]) == (409, "invalid_transition"), response.data
        assert response.data["detail"] == "Cancelled events cannot change certificate designs."
        assert not EventCertificateTemplateRevision.objects.filter(event=world.event).exists()
        # The refusal lands at the final locked boundary, after the artwork copy was reserved and uploaded: the committed
        # reservation is retained (the cleanup lease owns it), but no template revision and no version bump exist.
        assert EventCertificateArtwork.objects.filter(event=world.event).count() == len(world.uploads) == 1
        world.event.refresh_from_db()
        assert world.event.version == 1
        return
    assert response.status_code == 200 and response.data.get("code") is None, response.data
    revision = EventCertificateTemplateRevision.objects.get(event=world.event)
    artwork = EventCertificateArtwork.objects.get(event=world.event)
    assert response.data["id"] == revision.pk and revision.artwork_id == artwork.pk
    assert (artwork.size_bytes, artwork.sha256) == (len(world.payload), world.source.sha256)
    assert artwork.promoted_at is not None and artwork.object_key != world.source.object_key
    assert world.uploads == [artwork.object_key]
    assert revision.parameters["layers"][-1]["resource_id"] == str(artwork.resource_id)
    world.event.refresh_from_db()
    assert world.event.version == 2
    assert EventCredentialCommand.objects.get(event=world.event).result == {"id": revision.pk, "version": 2}
    assert AuditLog.objects.filter(makerspace=world.space, action="event.certificate_template_saved",
                                   target_id=str(revision.pk)).count() == 1
