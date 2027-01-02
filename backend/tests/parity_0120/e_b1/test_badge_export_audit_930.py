"""Decision 930: the badge designer's "Export design" saves any unsaved edit, then downloads through the
`badge-export` route, so every export lands on the audit log and the file is the design just saved."""
import pytest

from apps.audit.models import AuditLog
from apps.card_designs import badge_format
from tests.l3_local.helpers import card_event, card_space, client, manager

pytestmark = pytest.mark.django_db
FEATURES = ("events.id_cards", "events.badge_designer")


def _badge(settings):
    return {"version": 2, "source": {"format": "badge_v1",
                                     "settings": badge_format.normalize({"colorMode": "colour", **settings})}}


def test_export_after_a_save_returns_the_saved_settings_and_records_the_audit_entry():
    space = card_space("eb930-export", features=FEATURES)
    event, sm = card_event(space), manager(space)
    api = client(sm)
    design = api.post(f"/api/v1/admin/events/{event.pk}/badge-designs/attendee", {}, format="json").json()["design"]
    saved = api.put(f"/api/v1/admin/card-designs/{design['id']}",
                    {"document": _badge({"template": "minimal"}), "revision": design["revision"]}, format="json")
    assert saved.status_code == 200, saved.content
    before = AuditLog.objects.filter(action="card_design.exported").count()

    exported = api.get(f"/api/v1/admin/card-designs/{design['id']}/badge-export")

    assert exported.status_code == 200, exported.content
    body = exported.json()
    assert body["kind"] == "spaceworks-event-badge" and body["version"] == 1
    assert body["settings"]["template"] == "minimal"
    rows = AuditLog.objects.filter(action="card_design.exported")
    assert rows.count() == before + 1
    row = rows.latest("created_at")
    assert row.actor_id == sm.pk and row.makerspace_id == space.pk and row.meta == {"design_id": design["id"]}


def test_someone_who_cannot_edit_the_design_cannot_export_it_and_nothing_is_audited():
    space = card_space("eb930-refuse", features=FEATURES)
    event, sm = card_event(space), manager(space)
    design_id = client(sm).post(f"/api/v1/admin/events/{event.pk}/badge-designs/attendee", {},
                                format="json").json()["design"]["id"]
    other = card_space("eb930-other", features=FEATURES)
    outsider = manager(other, "outsider")

    refused = client(outsider).get(f"/api/v1/admin/card-designs/{design_id}/badge-export")

    assert refused.status_code in (403, 404)
    assert not AuditLog.objects.filter(action="card_design.exported").exists()
