"""EVT-GAP-CD: edit-flow evidence for the ID-programme staff routes (`/api/v1/admin/id-programmes/<pk>/...`, `.../id-programme-cards/<pk>`).

Role families + tenancy per route, then the live and archived programme states and the pending / issued / revoked
card states. Decision recorded: an ARCHIVED programme stays staff-operable (cards can still be added, imported and decided
by staff); archive only closes registration and hides it from the active list (219(h) keeps its cards)."""
import pytest
from django.core import mail  # noqa: F401  (outbox is in-memory under test settings)

from apps.audit.models import AuditLog
from apps.id_programmes import cards as programme_cards, services
from apps.id_programmes.models import IdProgramme, IdProgrammeCard
from apps.organizations.models import Organization, OrganizationMakerspace
from tests.card_designs.flow_cd_world import ABSENT, assert_role_families, build, pair, send

pytestmark = pytest.mark.django_db
CSV = {"content": "Name,Email\nNew Person,new.person@example.test\n"}

PROGRAMME_ROUTES = [
    ("admin-id-programme", "patch", {"name": "Renamed"}), ("admin-id-programme", "delete", None),
    ("admin-id-programme-archive", "post", None), ("admin-id-programme-unarchive", "post", None),
    ("admin-id-programme-approval", "put", {"required": True}),
    ("admin-id-programme-cards", "post", {"name": "Zed", "email": "zed@example.test"}),
    ("admin-id-programme-decide", "post", {"action": "approve", "ids": [1]}),
    ("admin-id-programme-import-preview", "post", CSV),
    ("admin-id-programme-import", "post", {**CSV, "mapping": {"name": 0, "email": 1}}),
    ("admin-id-programme-card-jobs", "post", {"kind": "bulk_sheet"}), ("admin-id-programme-card-job-preview", "post", {}),
]
CARD_ROUTES = [
    ("admin-id-programme-card", "patch", {"name": "Renamed"}), ("admin-id-programme-card", "delete", None),
    ("admin-id-programme-card-email", "post", None), ("admin-id-programme-card-photo-request", "post", {}),
    ("admin-id-programme-card-photo", "post", {}), ("admin-id-programme-card-photo", "put", {}),
]


def _world(slug):
    w = build(slug)
    w.org = Organization.objects.create(name=f"Org {slug}", slug=f"org-{slug}")
    OrganizationMakerspace.objects.create(organization=w.org, makerspace=w.space, relationship="owner")
    w.prog = _programme(w, "Student ID")
    w.card = programme_cards.add(w.sm, w.prog, name="A", email="a@example.test")
    return w


def _programme(w, name):
    programme = services.create(w.sm, w.org, w.space, {"name": name})
    services.update(w.sm, programme, {"status": "active", "registration_open": True})
    programme.refresh_from_db()
    return programme


@pytest.mark.parametrize("name,method,body", PROGRAMME_ROUTES, ids=[f"{r[0]}-{r[1]}" for r in PROGRAMME_ROUTES])
def test_programme_routes_role_families_and_tenancy(name, method, body):
    w = _world("ipf-roles")
    assert_role_families(w, name, {"pk": w.prog.pk}, body=body, method=method)
    assert IdProgramme.objects.filter(pk=w.prog.pk, archived_at__isnull=True, name="Student ID").exists()


@pytest.mark.parametrize("name,method,body", CARD_ROUTES, ids=[f"{r[0]}-{r[1]}" for r in CARD_ROUTES])
def test_programme_card_routes_role_families_and_tenancy(name, method, body):
    w = _world("ipf-card-roles")
    assert_role_families(w, name, {"pk": w.card.pk}, body=body, method=method)
    w.card.refresh_from_db()
    assert w.card.name == "A" and w.card.status == "pending"


def test_creating_a_programme_needs_the_host_space_action_and_a_foreign_space_looks_missing():
    w = _world("ipf-create")
    url = {"organization_id": w.org.pk}
    body = {"makerspace_id": w.space.pk, "name": "Extra"}
    before = IdProgramme.objects.count()
    assert pair(send(w.inv, "admin-organization-id-programmes", url, body)) == (403, "permission_denied")
    assert pair(send(w.mem, "admin-organization-id-programmes", url, body)) == (404, "not_found")
    assert pair(send(None, "admin-organization-id-programmes", url, body)) == (401, "not_authenticated")
    foreign = send(w.fsm, "admin-organization-id-programmes", url, body)
    gone = send(w.fsm, "admin-organization-id-programmes", url, {**body, "makerspace_id": ABSENT})
    assert pair(foreign) == pair(gone) == (404, "not_found") and foreign.json() == gone.json()
    assert IdProgramme.objects.count() == before
    made = send(w.sm, "admin-organization-id-programmes", url, body)
    assert pair(made) == (201, None) and IdProgramme.objects.count() == before + 1
    assert AuditLog.objects.filter(action="id_programme.created", makerspace=w.space).count() == 2


def _archived(w, name="Archived ID"):
    programme = _programme(w, name)
    assert send(w.sm, "admin-id-programme-archive", {"pk": programme.pk}).status_code == 200
    programme.refresh_from_db()
    assert programme.archived_at is not None and programme.status == "closed"
    return programme


def test_archive_unarchive_are_idempotent_and_delete_refuses_a_programme_with_issued_cards():
    w = _world("ipf-archive")
    gone = _archived(w)
    stamp = gone.archived_at
    assert pair(send(w.sm, "admin-id-programme-archive", {"pk": gone.pk})) == (200, None)
    gone.refresh_from_db()
    assert gone.archived_at == stamp
    assert AuditLog.objects.filter(action="id_programme.archived", target_id=str(gone.pk)).count() == 1
    assert pair(send(w.sm, "admin-id-programme-unarchive", {"pk": w.prog.pk})) == (200, None)
    assert AuditLog.objects.filter(action="id_programme.unarchived", target_id=str(w.prog.pk)).count() == 0
    assert send(w.sm, "admin-id-programme-unarchive", {"pk": gone.pk}).json()["status"] == "closed"  # restore keeps it closed
    # An unused programme is deleted in both states; once a card was issued, delete is 409 archive_instead in both.
    spare, spare_archived = _programme(w, "Spare"), _archived(w, "Spare archived")
    for programme in (spare, spare_archived):
        assert send(w.sm, "admin-id-programme", {"pk": programme.pk}, method="delete").status_code == 204
        assert not IdProgramme.objects.filter(pk=programme.pk).exists()
    issued = programme_cards.add(w.sm, w.prog, name="Issued", email="issued@example.test")
    programme_cards.decide(w.sm, w.prog, "approve", [issued.pk])
    refused = send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, method="delete")
    assert pair(refused) == (409, "archive_instead")
    send(w.sm, "admin-id-programme-archive", {"pk": w.prog.pk})
    assert pair(send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, method="delete")) == (409, "archive_instead")
    assert IdProgrammeCard.objects.filter(pk=issued.pk, status="approved").exists()


def test_editing_an_archived_programme_keeps_it_closed_and_refuses_reopening():
    w = _world("ipf-edit")
    gone = _archived(w)
    renamed = send(w.sm, "admin-id-programme", {"pk": gone.pk}, {"name": "Renamed archived"}, "patch")
    assert pair(renamed) == (200, None)
    reopen = send(w.sm, "admin-id-programme", {"pk": gone.pk}, {"status": "active"}, "patch")
    assert reopen.status_code == 400 and "status" in reopen.json()
    live = send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, {"name": "Renamed live"}, "patch")
    assert pair(live) == (200, None)
    gone.refresh_from_db()
    assert (gone.name, gone.status, gone.archived_at is not None) == ("Renamed archived", "closed", True)
    for name, field in (("admin-id-programme-approval", {"required": True}),):
        for programme in (w.prog, gone):
            assert pair(send(w.sm, name, {"pk": programme.pk}, field, "put")) == (200, None)


def test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme():
    w = _world("ipf-staff-ops")
    gone = _archived(w)
    for index, programme in enumerate((w.prog, gone)):
        empty = send(w.sm, "admin-id-programme-card-job-preview", {"pk": programme.pk}, {})
        assert pair(empty) == (200, None) and empty.json()["total"] == 0  # nobody approved yet: nothing to draw
        added = send(w.sm, "admin-id-programme-cards", {"pk": programme.pk},
                     {"name": f"P{index}", "email": f"p{index}@example.test"})
        assert pair(added) == (201, None), added.content
        decided = send(w.sm, "admin-id-programme-decide", {"pk": programme.pk},
                       {"action": "approve", "ids": [added.json()["id"]]})
        assert pair(decided) == (200, None) and decided.json() == {"changed": 1}
        preview = send(w.sm, "admin-id-programme-import-preview", {"pk": programme.pk}, CSV)
        assert pair(preview) == (200, None) and preview.json()["to_create"] == 1
        done = send(w.sm, "admin-id-programme-import", {"pk": programme.pk},
                    {**CSV, "mapping": preview.json()["mapping"], "approve": False, "dry_run": False})
        assert pair(done) == (200, None) and done.json()["created"] == 1
    assert AuditLog.objects.filter(action="id_programme.cards_imported").count() == 2


def test_card_edit_delete_and_email_by_card_state():
    w = _world("ipf-card-states")
    issued = programme_cards.add(w.sm, w.prog, name="Issued", email="issued@example.test")
    revoked = programme_cards.add(w.sm, w.prog, name="Revoked", email="revoked@example.test")
    programme_cards.decide(w.sm, w.prog, "approve", [issued.pk, revoked.pk])
    programme_cards.decide(w.sm, w.prog, "revoke", [revoked.pk], "left")
    rejected = programme_cards.add(w.sm, w.prog, name="Rejected", email="rejected@example.test")
    programme_cards.decide(w.sm, w.prog, "reject", [rejected.pk], "not eligible")
    revoked.refresh_from_db()
    rejected.refresh_from_db()
    assert revoked.status == "revoked" and revoked.sequence is not None and rejected.status == "rejected"
    for card in (w.card, issued, revoked, rejected):  # a name edit is allowed in every state
        edit = send(w.sm, "admin-id-programme-card", {"pk": card.pk}, {"name": f"New {card.pk}"}, "patch")
        assert pair(edit) == (200, None), edit.content
    assert pair(send(w.sm, "admin-id-programme-card", {"pk": issued.pk}, method="delete")) == (409, "revoke_instead")
    assert pair(send(w.sm, "admin-id-programme-card", {"pk": revoked.pk}, method="delete")) == (409, "revoke_instead")
    assert IdProgrammeCard.objects.filter(pk__in=[issued.pk, revoked.pk]).count() == 2
    for card in (w.card, revoked, rejected):  # only a valid (issued, not revoked) card can be emailed
        refused = send(w.sm, "admin-id-programme-card-email", {"pk": card.pk})
        assert refused.status_code == 400 and "detail" in refused.json()
    sent = send(w.sm, "admin-id-programme-card-email", {"pk": issued.pk})
    assert pair(sent) == (202, None) and sent.json() == {"queued": True}
    again = send(w.sm, "admin-id-programme-card-email", {"pk": issued.pk})  # stamped: the cool-down refuses a repeat
    assert again.status_code == 400 and "detail" in again.json()
    for card in (w.card, rejected):  # never issued (no number): a hard delete is allowed
        assert pair(send(w.sm, "admin-id-programme-card", {"pk": card.pk}, method="delete")) == (204, None)
        assert not IdProgrammeCard.objects.filter(pk=card.pk).exists()
    for card in (issued, revoked):  # a photo request is accepted for any existing card and is idempotent per card
        asked = send(w.sm, "admin-id-programme-card-photo-request", {"pk": card.pk}, {"reason": "blurry"})
        assert pair(asked) == (201, None)
        repeat = send(w.sm, "admin-id-programme-card-photo-request", {"pk": card.pk}, {"reason": "again"})
        assert repeat.json() == asked.json()


def test_card_photo_upload_is_refused_for_a_revoked_card_and_reaches_validation_for_a_waiting_or_issued_one():
    w = _world("ipf-photo")
    issued = programme_cards.add(w.sm, w.prog, name="Issued", email="issued@example.test")
    revoked = programme_cards.add(w.sm, w.prog, name="Revoked", email="revoked@example.test")
    programme_cards.decide(w.sm, w.prog, "approve", [issued.pk, revoked.pk])
    programme_cards.decide(w.sm, w.prog, "revoke", [revoked.pk], "left")
    rejected = programme_cards.add(w.sm, w.prog, name="Rejected", email="rejected@example.test")
    programme_cards.decide(w.sm, w.prog, "reject", [rejected.pk], "not eligible")
    for method in ("post", "put"):
        for card in (w.card, issued):  # pending and approved reach the body check: the empty body is what fails
            answer = send(w.sm, "admin-id-programme-card-photo", {"pk": card.pk}, {}, method)
            assert answer.status_code == 400 and "detail" not in answer.json(), (method, answer.content)
        for closed in (revoked, rejected):
            refused = send(w.sm, "admin-id-programme-card-photo", {"pk": closed.pk}, {}, method)
            assert refused.status_code == 400 and "detail" in refused.json()
    assert not AuditLog.objects.filter(action="card.photo_set_by_staff").exists()


@pytest.mark.parametrize("state", ["live", "archived"])
def test_a_card_job_queues_for_approved_cards_of_a_live_and_an_archived_programme(state):
    w = _world(f"ipf-job-{state}")
    programme = w.prog if state == "live" else _archived(w)
    nothing = send(w.sm, "admin-id-programme-card-jobs", {"pk": programme.pk}, {"kind": "bulk_sheet"})
    assert nothing.status_code == 400 and "targets" in nothing.json()  # nobody is approved yet
    card = programme_cards.add(w.sm, programme, name="Job holder", email="job@example.test")
    programme_cards.decide(w.sm, programme, "approve", [card.pk])
    queued = send(w.sm, "admin-id-programme-card-jobs", {"pk": programme.pk}, {"kind": "bulk_sheet"})
    assert pair(queued) == (201, None), queued.content
    from apps.card_designs.models import CardJob
    assert CardJob.objects.get(pk=queued.json()["id"]).targets == [card.pk]
    again = send(w.sm, "admin-id-programme-card-jobs", {"pk": programme.pk}, {"kind": "bulk_sheet"})
    assert pair(again) == (200, None) and again.json()["id"] == queued.json()["id"]  # idempotent per selection
    assert AuditLog.objects.filter(action="card_job.queued", makerspace=w.space).count() == 1


def test_revoke_reinstate_and_a_deleted_request_reach_the_holder_once_each(django_capture_on_commit_callbacks):
    from apps.integrations.models import NotificationEnvelope

    w = _world("d15-ids")
    holder = w.sm  # any account; the card is theirs
    card = IdProgrammeCard.objects.get(pk=w.card.pk)
    IdProgrammeCard.objects.filter(pk=card.pk).update(user=holder, source="form")
    told = NotificationEnvelope.objects.filter(recipient=holder, event="programme_card_decided")
    with django_capture_on_commit_callbacks(execute=True):
        programme_cards.decide(w.sm, w.prog, "approve", [card.pk])
    before = told.count()
    with django_capture_on_commit_callbacks(execute=True):  # the notices go out after the commit
        for action, reason in (("revoke", "lost"), ("revoke", "lost"), ("reinstate", "")):
            programme_cards.decide(w.sm, w.prog, action, [card.pk], reason)
    assert told.count() == before + 2  # the second revoke changes nothing
    other = programme_cards.add(w.sm, w.prog, name="B", email="", source="form", user=w.mem)
    with django_capture_on_commit_callbacks(execute=True):
        programme_cards.delete(w.sm, other)
    assert NotificationEnvelope.objects.filter(recipient=w.mem, context__removed=True).count() == 1
