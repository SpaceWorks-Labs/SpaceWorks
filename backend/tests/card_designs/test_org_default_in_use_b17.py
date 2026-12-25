"""backend-B17 r4 F1 (decision 2302): only the organisation's spaces that are in use count for its default card."""
import uuid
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
