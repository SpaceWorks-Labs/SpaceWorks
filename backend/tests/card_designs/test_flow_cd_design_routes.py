"""EVT-GAP-CD: edit-flow evidence for the design-id routes (`/api/v1/admin/card-designs/<pk>/...`).

Role families + tenancy for every design-id write route (one parametrised test, one case per route), then the live and
archived states of the routes that edit or publish designs. Archived overrides retain their history until unarchived."""
from uuid import uuid4

import pytest

from apps.audit.models import AuditLog
from apps.card_designs import resolution
from apps.card_designs.default_templates import build as template
from apps.card_designs.models import CardDesign
from tests.card_designs.flow_cd_world import (ABSENT, assert_role_families, build, override, pair, resolved_row,
                                              send)
from tests.lock_order_tracker import assert_parent_order, track_lock_order
from tests.parity_0120.e_b2.helpers import live_event

pytestmark = pytest.mark.django_db

ASSET = uuid4()
# (route name, method, extra url kwargs, body) -- every route whose first act is `authority.design_for`.
ROUTES = [
    ("admin-card-design", "put", {}, None), ("admin-card-design", "delete", {}, None),
    ("admin-card-design-apply-template", "post", {}, None), ("admin-card-design-approve", "post", {}, None),
    ("admin-card-design-reject", "post", {}, None), ("admin-card-design-archive", "post", {}, None),
    ("admin-card-design-unarchive", "post", {}, None), ("admin-card-design-publish", "post", {}, None),
    ("admin-card-design-submit", "post", {}, None), ("admin-card-design-reset", "post", {}, None),
    ("admin-card-design-import", "post", {}, None), ("admin-card-design-preview", "post", {}, None),
    ("admin-card-design-assets", "post", {}, None), ("admin-card-design-asset-finalize", "post", {}, None),
    ("admin-card-design-asset-library-delete", "delete", {"asset_id": ASSET}, None),
    ("admin-card-design-barcode", "post", {}, None), ("admin-card-design-csv-merge", "post", {}, None),
    ("admin-card-design-font-prepare", "post", {}, None), ("admin-card-design-badge-import", "post", {}, None),
    ("admin-card-design-badge-convert", "post", {}, None), ("admin-card-design-restore", "post", {"revision": 1}, None),
]


@pytest.mark.parametrize("name,method,extra,body", ROUTES, ids=[f"{r[0]}-{r[1]}" for r in ROUTES])
def test_design_routes_role_families_and_tenancy(name, method, extra, body):
    """Inventory manager (staff, no card action) 403, member 404, anonymous 401, foreign manager 404 == missing id."""
    w = build("cdf-roles")
    design = override(w)
    assert_role_families(w, name, {"pk": design.pk, **extra}, body=body, method=method)
    assert CardDesign.objects.filter(pk=design.pk, archived_at__isnull=True, revision=design.revision).exists()


def _two(slug):
    """A live never-published override and an archived one (different plans)."""
    from apps.makerspaces.models import MembershipPlan
    w = build(slug)
    live = override(w)
    w.plan = MembershipPlan.objects.create(makerspace=w.space, name="Yearly")
    gone = override(w)
    assert send(w.sm, "admin-card-design-archive", {"pk": gone.pk}).status_code == 200
    gone.refresh_from_db()
    assert gone.archived_at is not None
    return w, live, gone


def _doc(design):
    design.refresh_from_db()
    return {"document": template("bold", "member_cards"), "revision": design.revision}


def test_save_reset_and_template_apply_require_an_unarchived_design():
    w, live, gone = _two("cdf-edit")
    for design in (live, gone):
        expected = (409, "card_design_conflict") if design.archived_at else (200, None)
        saved = send(w.sm, "admin-card-design", {"pk": design.pk}, _doc(design), "put")
        assert pair(saved) == expected, saved.content
        design.refresh_from_db()
        if not design.archived_at:
            assert saved.json()["revision"] == design.revision == 2
        reset = send(w.sm, "admin-card-design-reset", {"pk": design.pk}, {"template": "minimal", "theme": "light"})
        assert pair(reset) == expected, reset.content
        design.refresh_from_db()
        applied = send(w.sm, "admin-card-design-apply-template", {"pk": design.pk},
                       {"template": "builtin:classic", "expected_revision": design.revision})
        assert pair(applied) == expected, applied.content
        stale = send(w.sm, "admin-card-design-apply-template", {"pk": design.pk},
                     {"template": "builtin:classic", "expected_revision": 1})
        if design.archived_at:
            assert pair(stale) == (409, "card_design_conflict")
        else:
            assert (stale.status_code, stale.data["revision"].code) == (409, "card_design_conflict")
    gone.refresh_from_db()
    live.refresh_from_db()
    assert gone.archived_at is not None and live.archived_at is None
    assert gone.revision == 1
    assert AuditLog.objects.filter(action="card_design.reset", target_id=str(live.pk)).count() == 1
    assert not AuditLog.objects.filter(action="card_design.reset", target_id=str(gone.pk)).exists()


def test_publish_goes_live_for_a_live_draft_and_refuses_archived_designs():
    w, live, gone = _two("cdf-publish")
    assert pair(send(w.sm, "admin-card-design", {"pk": live.pk}, _doc(live), "put")) == (200, None)
    ok = send(w.sm, "admin-card-design-publish", {"pk": live.pk})
    assert pair(ok) == (200, None)
    live.refresh_from_db()
    assert live.status == "published" and resolved_row(w.space, live.plan) == live
    archived = send(w.sm, "admin-card-design-publish", {"pk": gone.pk})
    assert pair(archived) == (409, "card_design_conflict")
    gone.refresh_from_db()
    assert gone.archived_at is not None and gone.status == "draft" and gone.published_revision is None
    assert resolved_row(w.space, gone.plan) != gone
    assert AuditLog.objects.filter(action="card_design.published").count() == 1


def test_archive_unarchive_are_idempotent_and_delete_refuses_anything_ever_published():
    w, live, gone = _two("cdf-archive")
    again = send(w.sm, "admin-card-design-archive", {"pk": gone.pk})
    assert pair(again) == (200, None)
    stamp = gone.archived_at
    gone.refresh_from_db()
    assert gone.archived_at == stamp
    assert AuditLog.objects.filter(action="card_design.archived", target_id=str(gone.pk)).count() == 1
    noop = send(w.sm, "admin-card-design-unarchive", {"pk": live.pk})
    assert pair(noop) == (200, None) and noop.json()["archived_at"] is None
    assert AuditLog.objects.filter(action="card_design.unarchived", target_id=str(live.pk)).count() == 0
    # Never published: a hard delete works in both states.  Ever published: 409 archive_instead in both states.
    sw, slive, sgone = _two("cdf-delete")
    for design in (slive, sgone):
        assert send(sw.sm, "admin-card-design", {"pk": design.pk}, method="delete").status_code == 204
        assert not CardDesign.objects.filter(pk=design.pk).exists()
    assert pair(send(w.sm, "admin-card-design-unarchive", {"pk": gone.pk})) == (200, None)
    for design in (live, gone):
        assert pair(send(w.sm, "admin-card-design", {"pk": design.pk}, _doc(design), "put")) == (200, None)
        assert pair(send(w.sm, "admin-card-design-publish", {"pk": design.pk})) == (200, None)
        if design == gone:
            assert pair(send(w.sm, "admin-card-design-archive", {"pk": design.pk})) == (200, None)
        refused = send(w.sm, "admin-card-design", {"pk": design.pk}, method="delete")
        assert pair(refused) == (409, "archive_instead")
        assert CardDesign.objects.filter(pk=design.pk).exists()


def test_restore_a_revision_requires_an_unarchived_design():
    w, live, gone = _two("cdf-restore")
    for design in (live, gone):
        if design == gone:
            assert pair(send(w.sm, "admin-card-design-unarchive", {"pk": design.pk})) == (200, None)
        saved = send(w.sm, "admin-card-design", {"pk": design.pk}, _doc(design), "put")
        assert pair(saved) == (200, None), saved.content
        if design == gone:
            assert pair(send(w.sm, "admin-card-design-archive", {"pk": design.pk})) == (200, None)
        design.refresh_from_db()
        expected = (409, "card_design_conflict") if design.archived_at else (200, None)
        restore = send(w.sm, "admin-card-design-restore", {"pk": design.pk, "revision": 1}, {"revision": design.revision})
        assert pair(restore) == expected, restore.content
        design.refresh_from_db()
        assert design.revision == (2 if design.archived_at else 3)
        missing = send(w.sm, "admin-card-design-restore", {"pk": design.pk, "revision": 99}, {"revision": design.revision})
        assert pair(missing) == (404, "not_found")
    assert gone.archived_at is not None


def test_body_validation_is_the_same_for_a_live_and_an_archived_design():
    """The routes that need an uploaded file, a CSV or a badge design refuse an empty body identically in both states."""
    w, live, gone = _two("cdf-parity")
    for name in ("admin-card-design-assets", "admin-card-design-asset-finalize", "admin-card-design-barcode",
                 "admin-card-design-csv-merge", "admin-card-design-font-prepare", "admin-card-design-import",
                 "admin-card-design-apply-template", "admin-card-design-preview"):
        answers = [send(w.sm, name, {"pk": design.pk}, {}) for design in (live, gone)]
        assert answers[0].status_code == 400 and pair(answers[0]) == pair(answers[1]), name
        assert answers[0].json() == answers[1].json(), name
    for name in ("admin-card-design-badge-import", "admin-card-design-badge-convert"):  # event-card-only routes
        answers = [send(w.sm, name, {"pk": design.pk}, {}) for design in (live, gone)]
        assert pair(answers[0]) == pair(answers[1]) == (404, "not_found"), name


def test_submit_approve_and_reject_with_nothing_waiting_are_refused_in_every_state():
    w, live, gone = _two("cdf-decide")
    for design in (live, gone):
        submit = send(w.sm, "admin-card-design-submit", {"pk": design.pk})
        expected = (409, "card_design_conflict") if design.archived_at else (400, "invalid")
        assert pair(submit) == expected
        for name in ("admin-card-design-approve", "admin-card-design-reject"):
            nothing = send(w.sm, name, {"pk": design.pk}, {"note": "n"})
            assert pair(nothing) == expected, (name, nothing.content)
    assert not AuditLog.objects.filter(action__in=["card_design.submitted", "card_design.approved",
                                                   "card_design.rejected"]).exists()
    assert send(w.sm, "admin-card-design", {"pk": ABSENT}, method="delete").status_code == 404


def _event_design(slug):
    """An event-card design whose edits need approval, a non-approver editor (event manager) and the space manager."""
    from apps.card_designs import approval, resolution
    from tests.l3_local.helpers import card_event, custom_staff
    w = build(slug, features=("events.id_cards",))
    editor = custom_staff(w.space, ["event_manager"], "cardeditor")
    approval.set_level(w.sm, w.space, "event", True)
    design = resolution.get_or_create(w.space, "event_card", actor=w.sm, event=card_event(w.space))[0]
    return w, editor, design


def test_submit_approve_and_reject_resume_after_unarchiving_an_event_design():
    from apps.card_designs.models import CardDesign
    for state in ("live", "archived"):
        w, editor, design = _event_design(f"cdf-flow-{state}")
        url = {"pk": design.pk}
        if state == "archived":
            assert pair(send(w.sm, "admin-card-design-archive", url)) == (200, None)
            assert pair(send(editor, "admin-card-design-submit", url)) == (409, "card_design_conflict")
            assert pair(send(w.sm, "admin-card-design-unarchive", url)) == (200, None)
        saved = send(editor, "admin-card-design", url, {"document": template("bold", "event_card"),
                                                        "revision": design.revision}, "put")
        assert pair(saved) == (200, None), saved.content
        assert send(editor, "admin-card-design-publish", url).status_code == 403  # needs approval: submit instead
        assert pair(send(editor, "admin-card-design-submit", url)) == (200, None)
        assert pair(send(editor, "admin-card-design-submit", url))[0] == 400  # already waiting
        assert pair(send(editor, "admin-card-design-approve", url, {})) == (403, "permission_denied")
        assert pair(send(editor, "admin-card-design-reject", url, {})) == (403, "permission_denied")
        design.refresh_from_db()
        assert design.status == "pending_approval"
        approved = send(w.sm, "admin-card-design-approve", url, {"note": "ok"})
        assert pair(approved) == (200, None)
        design.refresh_from_db()
        assert design.status == "published" and design.archived_at is None
        assert send(w.sm, "admin-card-design-approve", url, {}).status_code == 400  # nothing waiting any more
        # A second round: the editor saves again, submits, and the manager rejects with a note.
        again = send(editor, "admin-card-design", url, {"document": template("minimal", "event_card"),
                                                        "revision": design.revision}, "put")
        assert again.status_code == 200
        assert pair(send(editor, "admin-card-design-submit", url)) == (200, None)
        rejected = send(w.sm, "admin-card-design-reject", url, {"note": "Logo too small"})
        assert pair(rejected) == (200, None)
        design = CardDesign.objects.get(pk=design.pk)
        assert design.status == "published"  # a rejected edit leaves the published version in force
        assert AuditLog.objects.filter(action__in=["card_design.approved", "card_design.rejected"],
                                       target_id=str(design.pk)).count() == 2


def test_ticket_design_mutations_lock_makerspace_with_event_id_cards_off():
    space, event, manager = live_event("ticket-design-locks", features=("events.ticket_designs",))
    design, _ = resolution.get_or_create(space, "event_ticket", actor=manager, event=event)
    for route, body, method in (
        ("admin-card-design", {"document": design.document, "revision": design.revision}, "put"),
        ("admin-card-design-archive", {}, "post"),
        ("admin-card-design-unarchive", {}, "post"),
        ("admin-card-design", None, "delete"),
    ):
        with track_lock_order(extra_levels={CardDesign._meta.db_table: 3}) as traces:
            response = send(manager, route, {"pk": design.pk}, body, method)
        assert_parent_order(traces, CardDesign)
        if method == "delete":
            assert (response.status_code, response.content) == (204, b"")
        else:
            assert pair(response) == (200, None), response.content
    assert not CardDesign.objects.filter(pk=design.pk).exists()
