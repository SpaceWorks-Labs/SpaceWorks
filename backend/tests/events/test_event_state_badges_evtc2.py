"""EVT-GAP-C2: badge design save, badge and seed previews and seed install by event state (decision 1172).

None of these reads `Event.status`: they validate the document against the stock and the packaged seed catalogue, so a published,
a cancelled and a completed event all save the same design revision, render the same PDF preview (audited, never an issuance) and
install the same owned seed design. Kept apart: the credential boundary needs real transactions and a stubbed object store.
"""
import json
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.certificates import print_storage
from apps.events.certificates.print_models import EventBadgeTemplateRevision
from tests.events.staff_grant_helpers import grant_fixture

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
FIXTURES = Path(__file__).resolve().parent / "programme" / "contracts" / "fixtures"
SEED = json.loads((FIXTURES / "template-seed-v2.json").read_text(encoding="utf-8"))["badge_seed"]
SELECTION = {"kind": "badge", "theme": "light", "seed_id": "badge-classic", "seed_version": 1, "stock": "cr80-landscape"}
STATES = ["published", "cancelled", "completed"]


def _world(status, monkeypatch):
    monkeypatch.setattr(print_storage, "put", lambda key, content, mime: (len(content), sha256(content).hexdigest()))
    space, manager, _user, event, _grant = grant_fixture()
    event.status = status
    event.save(update_fields=["status"])
    client = APIClient()
    client.force_authenticate(manager)
    return space, event, client, f"/api/v1/admin/events/{event.pk}/"


@pytest.mark.parametrize("status", STATES)
def test_badge_design_save_and_preview_apply_in_every_event_state(status, monkeypatch):
    space, event, client, base = _world(status, monkeypatch)
    saved = client.post(base + "badges/designs/", {"operation_id": str(uuid4()), "expected_version": event.version,
        "stock": "cr80-landscape", "document": SEED["document"]}, format="json")
    assert saved.status_code == 201, saved.data
    row = EventBadgeTemplateRevision.objects.get(event=event)
    assert (saved.data["id"], saved.data["stock"], saved.data["event_version"], row.stock) == (
        row.pk, "cr80-landscape", event.version + 1, "cr80-landscape")
    preview = client.post(base + "badges/design-preview.pdf", {"stock": "cr80-landscape", "document": SEED["document"]},
                          format="json")
    assert (preview.status_code, preview["Content-Type"]) == (200, "application/pdf")
    assert preview.content.startswith(b"%PDF")
    assert list(AuditLog.objects.filter(makerspace=space, action="event.badge_design_previewed").values_list(
        "meta", flat=True)) == [{"stock": "cr80-landscape"}]
    assert EventBadgeTemplateRevision.objects.filter(event=event).count() == 1


@pytest.mark.parametrize("status", STATES)
def test_design_seed_preview_and_install_apply_in_every_event_state(status, monkeypatch):
    space, event, client, base = _world(status, monkeypatch)
    preview = client.post(base + "design-seeds/preview.pdf", SELECTION, format="json")
    assert (preview.status_code, preview["Content-Type"]) == (200, "application/pdf")
    assert preview.content.startswith(b"%PDF")
    assert list(AuditLog.objects.filter(makerspace=space, action="event.badge_design_previewed").values_list(
        "meta", flat=True)) == [{"seed_id": "badge-classic", "seed_version": 1}]
    assert not EventBadgeTemplateRevision.objects.filter(event=event).exists()
    operation = str(uuid4())
    installed = client.post(base + "design-seeds/install/", {**SELECTION, "operation_id": operation,
        "expected_version": event.version}, format="json", HTTP_IDEMPOTENCY_KEY=operation)
    assert installed.status_code == 201, installed.data
    assert (installed.data["event_id"], installed.data["kind"], installed.data["stock"]) == (
        event.pk, "badge", "cr80-landscape")
    row = EventBadgeTemplateRevision.objects.get(event=event)
    assert (installed.data["id"], row.stock) == (row.pk, "cr80-landscape")
