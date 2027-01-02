"""A4 ID-programme creation, archival, imports and card approval on real transports."""
import pytest
from django.apps import apps

from apps.id_programmes import services
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.id_programmes"])
def test_programme_archive_unarchive_delete_and_organization_list_keep_card_history(native, key):
    space, client, foreign, rows = world(native)
    programme, card = rows["programme"], rows["programme_card"]
    actor, org = rows["role"].member, programme.organization
    kwargs = {"pk": programme.pk}
    for name, archived in (("archive", True), ("unarchive", False)):
        data = exact(send(client, "admin-id-programme-" + name, kwargs))
        programme.refresh_from_db()
        assert (programme.archived_at is not None) is archived
        assert data["id"] == programme.pk
        assert type(card).objects.filter(pk=card.pk, programme=programme).count() == 1
        audit(space, "id_programme." + ("archived" if archived else "unarchived"), programme)
    disposable = services.create(actor, org, space, {"name": "A4 disposable programme"})
    delete_args = {"pk": disposable.pk}
    # A real on-state deletion is retained; a second disposable row is the
    # disabled/restored target so 404 cannot merely mean the row was deleted.
    exact(send(client, "admin-id-programme", delete_args, method="delete"), 204)
    assert not type(disposable).objects.filter(pk=disposable.pk).exists()
    audit(space, "id_programme.deleted", disposable)
    target = services.create(actor, org, space, {"name": "A4 retained delete target"})
    calls = [("admin-id-programme-archive", kwargs, {}, "post"),
        ("admin-id-programme-unarchive", kwargs, {}, "post"),
        ("admin-id-programme", {"pk": target.pk}, {}, "delete"),
        ("admin-id-programme-design", kwargs, {}, "get")]
    def outsiders():
        # 481/494/524 scoped browser objects; native fixed-selection refusal.
        for name, args, body, method in calls:
            with no_domain_writes():
                exact(send(foreign, name, args, body, method), 403 if native else 404,
                      "permission_denied" if native else "not_found")
    def restored():
        exact(send(client, "admin-id-programme-archive", kwargs))
        exact(send(client, "admin-id-programme-unarchive", kwargs))
        exact(send(client, "admin-id-programme", {"pk": target.pk}, method="delete"), 204)
        assert not type(target).objects.filter(pk=target.pk).exists()
        design = exact(send(client, "admin-id-programme-design", kwargs, method="get"))
        assert design["id"] == programme.card_designs.get().pk
    off_restore(space, key, [lambda fresh, n=n, a=a, b=b, m=m: send(client, n, a, b, m)
        for n, a, b, m in calls], outsider=outsiders, restored=restored)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.id_programmes"])
def test_programme_create_card_import_preview_apply_and_approve_retained(native, key):
    space, client, foreign, rows = world(native)
    org = rows["programme"].organization
    org_client = client_for(rows["role"].member, space, False) if native else client
    org_args, create = {"organization_id": org.pk}, {"makerspace_id": space.pk, "name": "A4 HTTP programme"}
    data = exact(send(org_client, "admin-organization-id-programmes", org_args, create), 201)
    programme = apps.get_model("id_programmes", "IdProgramme").objects.get(pk=data["id"])
    audit(space, "id_programme.created", programme)
    kwargs = {"pk": programme.pk}
    card_body = {"name": "A4 retained holder", "email": "a4-holder@example.test"}
    data = exact(send(client, "admin-id-programme-cards", kwargs, card_body), 201)
    card = apps.get_model("id_programmes", "IdProgrammeCard").objects.get(pk=data["id"])
    assert (card.programme_id, card.status, card.name) == (programme.pk, "pending", "A4 retained holder")
    csv = {"content": "Name,Email\nImported A4,a4-import@example.test\n"}
    preview = exact(send(client, "admin-id-programme-import-preview", kwargs, csv))
    assert (preview["rows_total"], preview["to_create"], preview["mapping"]) == (1, 1, {"name": 0, "email": 1})
    commit = {**csv, "mapping": preview["mapping"], "approve": False, "dry_run": False}
    imported = exact(send(client, "admin-id-programme-import", kwargs, commit))
    assert imported["created"] == 1
    imported_card = type(card).objects.get(programme=programme, source="import")
    assert (imported_card.name, imported_card.status) == ("Imported A4", "pending")
    audit(space, "id_programme.cards_imported", programme)
    decision = {"action": "approve", "ids": [card.pk]}
    assert exact(send(client, "admin-id-programme-decide", kwargs, decision)) == {"changed": 1}
    card.refresh_from_db()
    assert card.status == "approved" and card.id_number and card.issued_at is not None
    assert audit(space, "id_programme.cards_approved", programme).meta["count"] == 1
    next_programme = {**create, "name": "A4 post-restore programme"}
    calls = [("admin-organization-id-programmes", org_args, next_programme),
        ("admin-id-programme-cards", kwargs, {**card_body, "email": "a4-next@example.test"}),
        ("admin-id-programme-import-preview", kwargs, csv), ("admin-id-programme-import", kwargs, commit),
        ("admin-id-programme-decide", kwargs, decision)]
    def outsiders():
        # 494/524 preserves native selection. Scoped browser readers get 404.
        for name, args, body in calls[1:]:
            with no_domain_writes():
                exact(send(foreign, name, args, body), 403 if native else 404,
                      "permission_denied" if native else "not_found")
        if native:
            # 494/524: organization-derived management stays web-only; do not
            # rebind a fixed native staff grant to manufacture a successful call.
            for method in ("get", "post"):
                with no_domain_writes():
                    exact(send(client, "admin-organization-id-programmes", org_args, create, method),
                          403, "permission_denied")
    def restored():
        listed = exact(send(org_client, "admin-organization-id-programmes", org_args, method="get"))
        assert {p["id"] for p in listed} == {rows["programme"].pk, programme.pk}
        assert exact(send(client, "admin-id-programme-decide", kwargs, decision)) == {"changed": 0}
        data = exact(send(client, "admin-id-programme-import-preview", kwargs, csv))
        assert data["to_create"] == 0
        assert exact(send(client, "admin-id-programme-import", kwargs, commit))["created"] == 0
        exact(send(client, "admin-id-programme-cards", kwargs, calls[1][2]), 201)
        created = exact(send(org_client, "admin-organization-id-programmes", org_args, next_programme), 201)
        assert created["id"] != programme.pk
    off_restore(space, key, [lambda fresh, n=n, a=a, b=b: send(
        org_client if n == "admin-organization-id-programmes" else client, n, a, b) for n, a, b in calls],
        outsider=outsiders, restored=restored)
    # Lists are filtered public-to-authority projections; no module-off oracle.
    before = domain_snapshot()
    field, original = disable(space, key)
    assert exact(send(org_client, "admin-organization-id-programmes", org_args, method="get")) == []
    restore(space, field, original)
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.id_programmes", "membership.id_programmes_import_sheets"])
def test_programme_sheet_import_uses_actual_preview_digest_and_keeps_imported_holder(native, key, monkeypatch):
    from hashlib import sha256
    from types import SimpleNamespace
    from apps.admin_api import import_sources_sheets as sheets
    space, client, foreign, rows = world(native)
    content = b"Name,Email\nA4 sheet holder,a4-sheet@example.test\n"
    digest = sha256(content).hexdigest()
    calls = []
    def fetch(url, **limits):
        assert limits == {"max_bytes": 2 * 1024 * 1024, "max_rows": 2000}
        calls.append(url)
        return SimpleNamespace(content=content, sha256=digest,
            response_fields=lambda: {"source": "google_sheet", "sheet_sha256": digest})
    monkeypatch.setattr(sheets, "fetch_sheet", fetch)  # external Google read only, not admission/authority
    args = {"pk": rows["programme"].pk}
    body = {"source": "google_sheet", "url": "https://docs.google.com/spreadsheets/d/A4public123/edit"}
    preview_name, apply_name = "admin-id-programme-import-preview", "admin-id-programme-import"
    preview = exact(send(client, preview_name, args, body))
    assert (preview["sheet_sha256"], preview["to_create"]) == (digest, 1)
    apply = {**body, "sheet_sha256": preview["sheet_sha256"], "mapping": preview["mapping"]}
    assert exact(send(client, apply_name, args, apply))["created"] == 1
    card = apps.get_model("id_programmes", "IdProgrammeCard").objects.get(programme=rows["programme"], source="import")
    assert card.name == "A4 sheet holder" and card.user_id is None
    assert audit(space, "id_programme.cards_imported", rows["programme"]).meta["source"] == "google_sheet"
    def outsider():
        for name, data in ((preview_name, body), (apply_name, apply)):
            with no_domain_writes():
                exact(send(foreign, name, args, data), 403 if native else 404,
                      "permission_denied" if native else "not_found")  # 481/494/524
    def restored():
        assert exact(send(client, preview_name, args, body))["to_create"] == 0
        assert exact(send(client, apply_name, args, apply))["created"] == 0
        assert type(card).objects.get(pk=card.pk).name == "A4 sheet holder"
    off_restore(space, key, [lambda fresh: send(client, preview_name, args, body),
        lambda fresh: send(client, apply_name, args, apply)],
        off=(404, "feature_disabled" if key.endswith("import_sheets") else "not_found"), outsider=outsider, restored=restored)
    assert len(calls) == 4  # off and foreign probes never fetch


@pytest.mark.parametrize("key", ["membership", "membership.id_programmes"])
def test_organization_programme_list_is_filtered_and_create_conceals_absent_standing(key):
    space, _, foreign, rows = world(False)
    name, args = "admin-organization-id-programmes", {"organization_id": rows["programme"].organization_id}
    body = {"makerspace_id": space.pk, "name": "Unrelated actor's programme"}
    def refused():
        # 481/494/520: an actor without host authority sees no programme; a
        # filtered collection is empty, and a scoped create conceals standing.
        with no_domain_writes():
            assert exact(send(foreign, name, args, method="get")) == []
            exact(send(foreign, name, args, body), 404, "not_found")
    refused()
    before = domain_snapshot()
    field, original = disable(space, key)
    refused()
    assert domain_snapshot() == before
    restore(space, field, original)
    refused()
    assert domain_snapshot() == before
