"""backend-B17 r4 F1 (decision 2302): only the organisation's spaces that are in use count for its default card."""
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.card_designs import org_default
from apps.card_designs.models import CardDesign, CardDesignAsset
from apps.data_export.classification_l3 import DATASET_SPECS
from apps.makerspaces.models import Makerspace
from apps.tenant_rls.context import tenant_context


def _space(pk, *, archived=False, state="active"):
    return Makerspace(pk=pk, lifecycle_state=state,
                      archived_at=datetime(2026, 1, 1, tzinfo=timezone.utc) if archived else None)


def test_an_archived_or_paused_owned_space_is_not_asked(monkeypatch):
    spaces = {1: _space(1, archived=True), 2: _space(2), 3: _space(3, state="suspended")}
    monkeypatch.setattr(org_default, "owned_space_ids", lambda _organization_id: [1, 2, 3])
    monkeypatch.setattr(Makerspace.objects, "in_bulk", lambda ids: {i: spaces[i] for i in ids}, raising=False)
    monkeypatch.setattr(rbac, "scope_by_action", lambda *_, **__: SimpleNamespace(count=lambda: 1))  # space 2 only
    with tenant_context(2):
        assert org_default.can_manage(object(), 8) is True


@pytest.mark.parametrize("model, own, shared", [
    ("card_designs.CardDesign", {"makerspace": 5}, "organization"),
    ("card_designs.CardDesignRevision", {"design__makerspace": 5}, "design__organization"),
    ("card_designs.CardDesignApproval", {"design__makerspace": 5}, "design__organization"),
])
def test_a_space_does_not_take_an_organisations_design_to_another_server(model, own, shared):
    predicate = DATASET_SPECS[model][1]
    assert predicate.includes({**own, shared: None}, 5) is True
    assert predicate.includes({**own, shared: 8}, 5) is False
    assert f"{shared}__isnull" in str(predicate.as_q(5))


@pytest.mark.parametrize("archived", [False, True], ids=["open-source", "closed-source"])
def test_a_move_admits_the_write_on_the_space_it_leaves_only_when_that_space_is_open(monkeypatch, archived):
    from apps.card_designs import org_default_home
    from apps.card_designs.models import CardDesignRevision
    from apps.tenant_rls import context

    target, source = _space(1), _space(2, archived=archived)  # the card sits on 2 and belongs on 1
    design = SimpleNamespace(pk=7, makerspace=source, document=None, published_document=None,
                             save=lambda **_: None)
    rows = SimpleNamespace(values_list=lambda *_, **__: SimpleNamespace(first=lambda: source.pk))
    checked, locks = [], []
    monkeypatch.setattr(context, "bind", lambda _binding: nullcontext())
    monkeypatch.setattr(org_default, "owned_space_ids", lambda _organization_id: [1, 2])
    monkeypatch.setattr(org_default_home, "_lock_organization", lambda _organization_id: None)
    monkeypatch.setattr(Makerspace.objects, "in_bulk", lambda ids: {1: target, 2: source}, raising=False)
    monkeypatch.setattr(CardDesign.objects, "filter", lambda **_: rows, raising=False)
    monkeypatch.setattr(org_default_home, "lock_domain_parent",
                        lambda *_, **__: SimpleNamespace(first=lambda: design))
    monkeypatch.setattr(org_default_home, "assert_write_allowed", checked.append)
    monkeypatch.setattr(org_default_home, "lock_makerspaces",
                        lambda ids, *, role, **_: locks.extend((pk, role) for pk in ids))
    monkeypatch.setattr(CardDesignRevision.objects, "filter",
                        lambda **_: SimpleNamespace(values_list=lambda *_, **__: []), raising=False)
    monkeypatch.setattr(CardDesignAsset.objects, "select_for_update",
                        lambda: SimpleNamespace(filter=lambda **_: []), raising=False)
    monkeypatch.setattr(org_default_home.audit, "record", lambda *_, **__: None)

    org_default_home.rehome.__wrapped__(None, 9)

    assert design.makerspace is target
    assert checked == ([1] if archived else [1, 2])
    assert locks == [(1, "write")] + ([] if archived else [(2, "write")])


@pytest.mark.parametrize("table", ["card_designs_carddesign", "card_designs_carddesignasset"])
def test_only_the_move_out_of_a_closed_space_is_declared_to_the_write_tracker(table):
    from tests.write_admission_tracker import WriteAdmissionTracker

    site = ["card_designs/org_default_home.py:1:rehome", "card_designs/org_default_home.py:2:_move"]
    closed = [*site, "card_designs/org_default_home.py:3:_save_leaving_closed"]
    assert not WriteAdmissionTracker._exempt("UPDATE", table, site)
    assert WriteAdmissionTracker._exempt("UPDATE", table, closed)


@pytest.mark.django_db
def test_archiving_the_home_space_moves_the_design_and_keeps_its_copies_there(monkeypatch):
    from apps.accounts.models import User
    from apps.card_designs import org_default_home
    from apps.card_designs.default_templates import default_document
    from apps.makerspaces.lifecycle_archive import archive, unarchive
    from apps.organizations.models import Organization, OrganizationMakerspace
    from tests.fixed_roles.helpers import assign_builtin_roles
    from tests.l3_local.helpers import card_space, client, manager

    files = {"card-assets/old": b"png"}
    monkeypatch.setattr(org_default_home, "get_bytes", files.get)
    monkeypatch.setattr(org_default_home, "put_bytes", lambda key, data, _type: files.__setitem__(key, data))
    home, next_space = card_space("b17-arch-home"), card_space("b17-arch-next")
    organization = Organization.objects.create(name="Guild", slug="b17-arch-guild")
    for space in (home, next_space):
        OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    remaining = manager(next_space)
    picture = CardDesignAsset.objects.create(
        asset_id=uuid.uuid4(), makerspace=home, kind="background", object_key="card-assets/old",
        content_type="image/png",
        size_bytes=3, sha256="0" * 64, width_px=1, height_px=1, ready=True)
    document = default_document("member_cards")
    document["front"]["background"] = {"kind": "image", "asset_id": str(picture.asset_id)}
    design = CardDesign.objects.create(
        makerspace=home, domain="member_cards", organization=organization, document=document)
    root = User.objects.create_superuser("b17-arch-root", email="a@example.test", password="pw-long-1")
    assign_builtin_roles(remaining, home, "space_manager")

    archive(home, root)

    design.refresh_from_db()
    picture.refresh_from_db()
    assert design.makerspace_id == next_space.pk
    assert (picture.makerspace_id, picture.object_key) == (home.pk, "card-assets/old")  # never written to
    copy = CardDesignAsset.objects.get(makerspace=next_space)
    assert design.document["front"]["background"]["asset_id"] == str(copy.asset_id) != str(picture.asset_id)
    assert client(remaining).get(reverse("admin-card-design", args=[design.pk])).status_code == 200

    unarchive(Makerspace.objects.get(pk=home.pk), root)
    design.refresh_from_db()
    assert design.makerspace_id == next_space.pk  # a holder still in use keeps it


@pytest.mark.django_db
def test_a_purge_falls_back_to_an_archived_owned_space_rather_than_deleting_the_design():
    from django.utils import timezone

    from apps.card_designs import org_default_home
    from apps.card_designs.default_templates import default_document
    from apps.organizations.models import Organization, OrganizationMakerspace
    from tests.l3_local.helpers import card_space

    gone, closed = card_space("b17-purge-gone"), card_space("b17-purge-closed")
    organization = Organization.objects.create(name="Guild", slug="b17-purge-guild")
    for space in (gone, closed):
        OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
        Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    design = CardDesign.objects.create(makerspace=gone, domain="member_cards", organization=organization,
                                       document=default_document("member_cards"))

    org_default_home.rehome_before_purge(None, gone.pk)

    design.refresh_from_db()
    assert design.makerspace_id == closed.pk


def _stuck_card(slug, monkeypatch):
    """The card and its picture on a space that has moved to another server; a second owned space is in use."""
    from django.utils import timezone

    from apps.accounts.models import User
    from apps.card_designs import org_default_home
    from apps.card_designs.default_templates import default_document
    from apps.organizations.models import Organization, OrganizationMakerspace
    from apps.tenant_migration.models import SourceMigrationGate
    from tests.l3_local.helpers import card_space

    files = {"card-assets/old": b"png"}
    monkeypatch.setattr(org_default_home, "get_bytes", files.get)
    monkeypatch.setattr(org_default_home, "put_bytes", lambda key, data, _type: files.__setitem__(key, data))
    gone, open_space = card_space(f"{slug}-gone"), card_space(f"{slug}-open")
    organization = Organization.objects.create(name="Guild", slug=f"{slug}-guild")
    for space in (gone, open_space):
        OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    picture = CardDesignAsset.objects.create(
        asset_id=uuid.uuid4(), makerspace=gone, kind="background", object_key="card-assets/old",
        content_type="image/png", size_bytes=3, sha256="0" * 64, width_px=1, height_px=1, ready=True)
    document = default_document("member_cards")
    document["front"]["background"] = {"kind": "image", "asset_id": str(picture.asset_id)}
    design = CardDesign.objects.create(
        makerspace=gone, domain="member_cards", organization=organization, document=document)
    Makerspace.objects.filter(pk=gone.pk).update(archived_at=timezone.now(), storage_bytes_used=3)
    SourceMigrationGate.objects.create(
        makerspace=gone, state=SourceMigrationGate.State.MIGRATED_OUT, owner_id=uuid.uuid4(),
        heartbeat_at=timezone.now(), lease_expires_at=timezone.now())
    root = User.objects.create_superuser(f"{slug}-root", email=f"{slug}@example.test", password="pw-long-1")
    return organization, gone, open_space, design, picture, root


@pytest.mark.django_db
def test_a_card_stuck_on_a_space_that_moved_away_leaves_it_without_writing_its_pictures(monkeypatch):
    from apps.card_designs import org_default_home

    organization, gone, open_space, design, picture, root = _stuck_card("b17-stuck", monkeypatch)

    org_default_home.rehome(root, organization.pk)

    design.refresh_from_db()
    picture.refresh_from_db()
    gone.refresh_from_db()
    assert design.makerspace_id == open_space.pk
    assert (picture.makerspace_id, picture.object_key, gone.storage_bytes_used) == (gone.pk, "card-assets/old", 3)
    copy = CardDesignAsset.objects.get(makerspace=open_space)
    assert design.document["front"]["background"]["asset_id"] == str(copy.asset_id)


@pytest.mark.django_db
def test_a_purge_of_a_space_that_moved_away_carries_the_pictures_and_leaves_its_count(monkeypatch):
    from apps.card_designs import org_default_home

    _organization, gone, open_space, design, picture, root = _stuck_card("b17-carry", monkeypatch)

    org_default_home.rehome_before_purge(root, gone.pk)

    design.refresh_from_db()
    picture.refresh_from_db()
    gone.refresh_from_db()
    assert (design.makerspace_id, picture.makerspace_id) == (open_space.pk, open_space.pk)
    assert gone.storage_bytes_used == 3

