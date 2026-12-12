"""EVT-GAP-C2: badge print job creation (print-create) by event state (decision 1172).

`print_workflow.create` selects only registrations that pass `credentials.workflow.require_eligible`, which accepts a published or
completed event. A published and a completed event therefore render a ready job (202, no row failures); a cancelled event finds no
eligible registration and refuses 409 `print_ineligible`, creating no job.
"""
import base64
import json
from hashlib import sha256
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.certificates import print_storage
from apps.events.certificates.print_models import BadgePrintJob, EventBadgeTemplateRevision
from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register
from tests.events.programme.certificates.test_layers import FIXTURES

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def _create(status, settings, monkeypatch):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()
    stored = {}

    def put(key, content, mime):
        stored[key] = content
        return len(content), sha256(content).hexdigest()

    monkeypatch.setattr(print_storage, "put", put)
    monkeypatch.setattr(print_storage, "read", lambda key, digest: stored[key])
    space = make_space(f"evtc2-print-{status}")
    event, actor, member = make_event(space), make_staff(space), make_member(space)
    registration = register(event, member, status="attended")
    seed = json.loads((FIXTURES / "template-seed-v2.json").read_text())["badge_seed"]
    revision = EventBadgeTemplateRevision.objects.create(event=event, stock=seed["stock"], document=seed["document"])
    event.status = status
    event.save(update_fields=["status"])
    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(f"/api/v1/admin/events/{event.pk}/badges/print-jobs/", {
        "operation_id": str(uuid4()), "expected_version": event.version, "registration_ids": [registration.pk],
        "template_revision": revision.pk, "stock": revision.stock, "include_photo": False}, format="json")
    return client, event, registration, response


@pytest.mark.parametrize("status", ["published", "completed"])
def test_print_job_is_created_and_rendered_on_a_published_or_completed_event(status, settings, monkeypatch):
    _, event, registration, response = _create(status, settings, monkeypatch)
    assert response.status_code == 202, response.data
    assert (response.data["state"], response.data["row_failures"]) == ("ready", [])
    job = BadgePrintJob.objects.get(event=event)
    assert (job.pk, job.registration_ids) == (response.data["job_id"], [registration.pk])


def test_print_job_is_refused_print_ineligible_on_a_cancelled_event(settings, monkeypatch):
    _, event, _registration, response = _create("cancelled", settings, monkeypatch)
    assert (response.status_code, response.data["code"]) == (409, "print_ineligible"), response.data
    assert not BadgePrintJob.objects.filter(event=event).exists()


def test_ready_badge_print_job_streams_pdf_for_staff(settings, monkeypatch):
    client, event, registration, created = _create("published", settings, monkeypatch)
    assert created.status_code == 202, created.data
    job = BadgePrintJob.objects.get(event=event, pk=created.data["job_id"])
    assert (job.state, job.registration_ids) == ("ready", [registration.pk])

    response = client.get(reverse("events-programme-admin-badge-print-download",
                                  kwargs={"pk": event.pk, "job_id": job.pk}))
    assert (response.status_code, response["Content-Type"]) == (200, "application/pdf")
    assert b"".join(response.streaming_content)
