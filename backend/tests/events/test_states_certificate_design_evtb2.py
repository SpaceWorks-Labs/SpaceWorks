"""EVT-GAP-B2 states cells for the certificate design routes: template POST and PUT, preview POST, artwork presign
and finalize (decisions 1123, 1150, 1172).

Contract (`services_certificate_templates._locked`): a CANCELLED event cannot change its certificate design, so
saving a template revision, reserving artwork and attaching artwork answer 409 `invalid_transition` "Cancelled events
cannot change certificate designs." and write nothing. A published AND a completed event take every change. The preview is a
read-only render and answers in every state. Live proofs of the same bodies: test_lane_e_designs.py (template POST and
preview), test_certificate_artwork_routes_cx5.py (presign and finalize).
"""
from copy import deepcopy
from unittest.mock import Mock
from uuid import uuid4

import pytest

from apps.events.certificate_templates import DEFAULT_CERTIFICATE_TEMPLATE
from apps.events.models import Event, EventCertificateArtwork, EventCertificateTemplateRevision
from tests.events.collab_helpers import client_for
from tests.events.test_certificate_artwork_routes_cx5 import artwork, finalize_url, reserve_url  # noqa: F401
from tests.events.test_lane_e_artwork import png

pytestmark = pytest.mark.django_db
STATES = ["published", "completed", "cancelled"]
DETAIL = "Cancelled events cannot change certificate designs."


def _set(event, status):
    Event.objects.filter(pk=event.pk).update(status=status)
    event.refresh_from_db()


def _expect(response, status):
    if status == "cancelled":
        assert (response.status_code, response.data["code"], str(response.data["detail"])) == (409, "invalid_transition", DETAIL), response.data
        return False
    return True


@pytest.mark.parametrize("status", STATES)
def test_template_post_and_put_apply_unless_the_event_is_cancelled(artwork, status):
    _space, manager, _editor, event, _grant, _fake = artwork
    _set(event, status)
    client = client_for(manager)
    url = f"/api/v1/admin/events/{event.pk}/certificate-template/"
    created = client.post(url, {"parameters": deepcopy(DEFAULT_CERTIFICATE_TEMPLATE)}, format="json")
    command = client.put(url, {"operation_id": str(uuid4()), "expected_version": event.version,
                               "parameters": deepcopy(DEFAULT_CERTIFICATE_TEMPLATE)}, format="json")
    applied = EventCertificateTemplateRevision.objects.filter(event=event).count()
    if _expect(created, status) and _expect(command, status):
        assert created.status_code == 201, created.data
        assert (command.status_code, command.data["state"], command.data["event_id"]) == (200, "applied", event.pk), command.data
        assert applied == 2
    else:
        assert applied == 0


@pytest.mark.parametrize("status", STATES)
def test_the_certificate_preview_renders_in_every_event_state(artwork, status, monkeypatch):
    _space, manager, _editor, event, _grant, _fake = artwork
    _set(event, status)
    render = Mock(return_value=b"%PDF-1.4 sample")
    monkeypatch.setattr("apps.events.views_certificate_templates.render_certificate_pdf", render)
    response = client_for(manager).post(f"/api/v1/admin/events/{event.pk}/certificate-template/preview.pdf",
                                        {"parameters": deepcopy(DEFAULT_CERTIFICATE_TEMPLATE)}, format="json")
    assert response.status_code == 200 and response.content == b"%PDF-1.4 sample", response.content
    assert response["Content-Type"] == "application/pdf" and render.call_count == 1
    assert not EventCertificateTemplateRevision.objects.filter(event=event).exists()


@pytest.mark.parametrize("status", STATES)
def test_artwork_presign_applies_unless_the_event_is_cancelled(artwork, status):
    _space, manager, _editor, event, _grant, _fake = artwork
    _set(event, status)
    response = client_for(manager).post(reserve_url(event), {"content_type": "image/png", "content_length": len(png())},
                                        format="json")
    if _expect(response, status):
        assert response.status_code == 201 and response.json()["upload_url"] == "https://private.test/upload", response.content
        assert EventCertificateArtwork.objects.filter(event=event).count() == 1
    else:
        assert not EventCertificateArtwork.objects.filter(event=event).exists()


@pytest.mark.parametrize("status", STATES)
def test_artwork_finalize_applies_unless_the_event_is_cancelled(artwork, status):
    _space, manager, _editor, event, _grant, fake = artwork
    client = client_for(manager)
    reserved = client.post(reserve_url(event), {"content_type": "image/png", "content_length": len(png())}, format="json")
    row = EventCertificateArtwork.objects.get(pk=reserved.json()["id"])
    fake.objects["staging/" + row.object_key] = png("red")
    _set(event, status)
    response = client.post(finalize_url(event, row.pk), {}, format="json")
    row.refresh_from_db()
    if _expect(response, status):
        assert response.status_code == 200 and response.json() == {"id": row.pk, "resource_id": str(row.resource_id)}
        assert row.promoted_at is not None
    else:
        assert row.promoted_at is None
