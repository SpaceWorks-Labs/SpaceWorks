"""backend-B17 r5 F1: a one-space restore never treats an organisation's card design as the space's own."""
import json
import uuid
from unittest.mock import Mock

import pytest

from apps.backup import space_restore_org_cards as org_cards
from apps.backup import space_restore_graph as graph
from apps.backup import space_restore_objects
from apps.backup import space_restore_plan as plan

PICTURE = str(uuid.uuid4())


def _archive(root, objects=(), **files):
    (root / "tenant").mkdir()
    manifest = {"scope": "makerspace", "makerspace_id": 5, "storage": {"objects": list(objects)}}
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for label, rows in files.items():
        (root / "tenant" / plan.file_name(label.replace("__", "."))).write_text(json.dumps(rows), encoding="utf-8")
    return plan.SpaceArchive(root)


def test_an_old_backup_does_not_bring_back_an_organisations_design(tmp_path):
    archive = _archive(tmp_path, **{
        "card_designs__CardDesign": [{"pk": 1, "fields": {"organization": 8}}, {"pk": 2, "fields": {"organization": None}}],
        "card_designs__CardDesignRevision": [{"pk": 3, "fields": {"design": 1}}, {"pk": 4, "fields": {"design": 2}}],
        "card_designs__CardDesignApproval": [{"pk": 5, "fields": {"design": 1}}],
    })
    assert archive.pks("card_designs.CardDesign") == {2}
    assert archive.pks("card_designs.CardDesignRevision") == {4}
    assert archive.pks("card_designs.CardDesignApproval") == set()


def _file(key):
    return {"bucket_kind": "private", "key": key, "sha256": "0" * 64, "content_type": "image/png"}


def test_the_file_of_a_left_out_picture_is_neither_required_nor_uploaded(tmp_path, monkeypatch):
    storage = Mock()
    monkeypatch.setattr(space_restore_objects, "object_storage", storage)
    monkeypatch.setattr(org_cards, "_live_assets_that_stay", lambda _space, _pks: {7})
    archive = _archive(tmp_path, objects=[_file("card-assets/5/shared")], **{
        "card_designs__CardDesignAsset": [{"pk": 7, "fields": {"object_key": "card-assets/5/shared"}}]})

    space_restore_objects.validate_archive_objects(archive)
    report = space_restore_objects.restore_objects(archive, "op")

    assert (report["objects_restored"], report["objects_verified"], report["archived"]) == (0, 0, set())
    assert not storage.method_calls


@pytest.mark.parametrize("label, column", [
    (org_cards.DESIGN, '"organization_id" IS NULL'), *((label, '"organization_id" IS NULL') for label in org_cards.PARTS),
    (org_cards.ASSET, '"asset_id" IN'),
])
def test_the_live_rows_a_restore_removes_leave_them_out(monkeypatch, label, column):
    monkeypatch.setattr(org_cards, "shared_asset_ids", lambda: {PICTURE})
    assert column in str(plan.live_queryset(label, 5).query)


def test_the_kept_types_are_everything_that_points_at_a_design():
    assert {model._meta.label for model, _ in graph.inbound_edges(org_cards.DESIGN)} == set(org_cards.PARTS)


@pytest.mark.django_db
def test_a_restore_leaves_a_moved_design_and_a_newly_arrived_one_alone(tmp_path):
    from apps.card_designs.default_templates import default_document
    from apps.card_designs.models import CardDesign, CardDesignAsset
    from apps.organizations.models import Organization
    from tests.l3_local.helpers import card_space

    here, there = card_space("b17-restore-here"), card_space("b17-restore-there")
    organization = Organization.objects.create(name="Guild", slug="b17-restore-guild")

    def picture(space):
        return CardDesignAsset.objects.create(
            asset_id=uuid.uuid4(), makerspace=space, kind="background",
            object_key=f"card-assets/{uuid.uuid4().hex}",
            content_type="image/png", size_bytes=3, sha256="0" * 64, width_px=1, height_px=1, ready=True)

    moved, arrived = picture(there), picture(here)
    document = default_document("member_cards")
    document["front"]["background"] = {"kind": "image", "asset_id": str(arrived.asset_id)}
    design = CardDesign.objects.create(
        makerspace=here, domain="member_cards", organization=organization, document=document)
    archive = _archive(tmp_path, objects=[_file(moved.object_key)], **{
        "card_designs__CardDesign": [{"pk": design.pk, "fields": {"organization": organization.pk}}],
        "card_designs__CardDesignAsset": [{"pk": moved.pk, "fields": {"object_key": moved.object_key}}],
    })
    archive.makerspace_id = here.pk

    assert not plan.live_queryset(org_cards.DESIGN, here.pk).exists()
    assert not plan.live_queryset(org_cards.ASSET, here.pk).exists()
    assert archive.pks(org_cards.DESIGN) == archive.pks(org_cards.ASSET) == set()
    space_restore_objects.validate_archive_objects(archive)
    assert space_restore_objects.restore_objects(archive, "op")["objects_restored"] == 0
