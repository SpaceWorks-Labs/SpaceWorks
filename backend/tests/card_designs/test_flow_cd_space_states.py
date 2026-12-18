"""EVT-GAP-CD: the space-keyed card settings and queue routes in their live state (these pages have no archived state:
the space's settings exist once and are rewritten in place). Pinned from probe evtcd-2."""
import pytest

from apps.audit.models import AuditLog
from apps.card_designs.models import CardJob, CardPhotoBatch
from apps.makerspaces.models import MembershipTitle
from tests.card_designs.flow_cd_world import ABSENT, pair, rich_world, send

pytestmark = pytest.mark.django_db


def test_approval_levels_set_and_clear():
    w = rich_world("cdss-approval")
    url = {"makerspace_id": w.space.pk}
    on = send(w.sm, "admin-card-approval-levels", url, {"group": "membership", "required": True}, "put")
    assert pair(on) == (200, None)
    assert next(g for g in on.json()["groups"] if g["group"] == "membership")["space"] is True
    cleared = send(w.sm, "admin-card-approval-levels", url, {"group": "membership", "required": None}, "put")
    assert next(g for g in cleared.json()["groups"] if g["group"] == "membership")["space"] is None
    bad = send(w.sm, "admin-card-approval-levels", url, {"group": "nonsense", "required": True}, "put")
    assert bad.status_code == 400 and "group" in bad.json()


def test_number_schemes_save_a_draft_for_the_space_and_for_a_title():
    w = rich_world("cdss-number")
    url = {"makerspace_id": w.space.pk}
    body = {"prefix": "MEM", "pattern": "{PREFIX}-{SEQ:4}"}
    saved = send(w.sm, "admin-card-number-schemes", url, body, "put")
    assert pair(saved) == (200, None) and saved.json()["draft_prefix"] == "MEM" and saved.json()["pending"] is True
    title = MembershipTitle.objects.create(makerspace=w.space, name="Elder")
    titled = send(w.sm, "admin-card-number-scheme-title", {**url, "title_id": title.pk}, body, "put")
    assert pair(titled) == (200, None) and titled.json()["title_id"] == title.pk
    assert pair(send(w.sm, "admin-card-number-scheme-title", {**url, "title_id": ABSENT}, body, "put")) == (404, "not_found")
    bad = send(w.sm, "admin-card-number-schemes", url, {"prefix": "m", "pattern": "NO-SEQ"}, "put")
    assert bad.status_code == 400
    assert AuditLog.objects.filter(action="card_number_scheme.updated", makerspace=w.space).count() == 2


def test_staff_card_settings_and_brand_kit_save():
    w = rich_world("cdss-settings")
    url = {"makerspace_id": w.space.pk}
    saved = send(w.sm, "admin-staff-card-settings", url, {"prefix": "TEAM", "pattern": "{PREFIX}-{SEQ:4}"}, "put")
    assert pair(saved) == (200, None) and saved.json()["prefix"] == "TEAM" and saved.json()["preview"][0] == "TEAM-0001"
    missing = send(w.sm, "admin-makerspace-card-brand-kit", url, {}, "put")
    assert missing.status_code == 400 and "expected_revision" in missing.json()
    stale = send(w.sm, "admin-makerspace-card-brand-kit", url, {"expected_revision": 99, "heading_font": "Inter"}, "put")
    assert stale.status_code == 409


def test_templates_are_saved_from_a_design_and_refuse_a_missing_file_or_name():
    from apps.card_designs import resolution
    w = rich_world("cdss-templates")
    url = {"makerspace_id": w.space.pk}
    assert send(w.sm, "admin-card-templates", url, {}).status_code == 400
    assert send(w.sm, "admin-card-template-import", url, {}).status_code == 400
    design = resolution.get_or_create(w.space, "member_cards", actor=w.sm)[0]
    made = send(w.sm, "admin-card-templates", url, {"design_id": design.pk, "name": "From design"})
    assert pair(made) == (201, None) and made.json()["name"] == "From design"
    assert AuditLog.objects.filter(makerspace=w.space, action__startswith="card_template.").exists()


def test_job_queues_and_previews_for_member_and_staff_cards():
    w = rich_world("cdss-jobs")
    url = {"makerspace_id": w.space.pk}
    for queue, preview in (("admin-member-card-jobs", "admin-member-card-job-preview"),
                           ("admin-staff-card-jobs", "admin-staff-card-job-preview")):
        assert send(w.sm, queue, url, {}).status_code == 400  # kind is required
        shown = send(w.sm, preview, url, {})
        assert pair(shown) == (200, None) and shown.json()["paper"] == "a4"
    CardJob.objects.all().delete()
    queued = send(w.sm, "admin-member-card-jobs", url, {"kind": "bulk_sheet"})
    assert pair(queued) == (201, None), queued.content
    clash = send(w.sm, "admin-staff-card-jobs", url, {"kind": "bulk_sheet"})
    assert clash.status_code == 400  # one running print job per space
    assert AuditLog.objects.filter(action="card_job.queued", makerspace=w.space).count() == 1


def test_photo_batch_create_cancel_and_the_routes_of_a_cancelled_batch():
    w = rich_world("cdss-batch")
    url = {"makerspace_id": w.space.pk}
    assert send(w.sm, "admin-card-photo-batches", url, {}).status_code == 400
    no_consent = send(w.sm, "admin-card-photo-batches", url, {"kind": "member_card", "holders_consented": False})
    assert no_consent.status_code == 400
    kw = {**url, "batch_id": w.batch.pk}
    nothing = send(w.sm, "admin-card-photo-batch-apply", kw)
    assert pair(nothing) == (400, "invalid") and "No photo is chosen" in nothing.json()["detail"]
    assert pair(send(w.sm, "admin-card-photo-batch-item", {**kw, "item_id": 1}, {}, "patch")) == (404, "not_found")
    cancelled = send(w.sm, "admin-card-photo-batch", kw, method="delete")
    assert pair(cancelled) == (200, None) and cancelled.json()["state"] == "cancelled"
    assert CardPhotoBatch.objects.get(pk=w.batch.pk).state == "cancelled"
    closed = send(w.sm, "admin-card-photo-batch-apply", kw)
    assert closed.status_code == 400  # a cancelled batch is no longer open
    again = send(w.sm, "admin-card-photo-batch", kw, method="delete")
    assert again.status_code == 400  # cancelling a batch that is no longer open is refused, not repeated
    assert CardPhotoBatch.objects.get(pk=w.batch.pk).state == "cancelled"
