"""Archived rows that point at something deleted since the backup (backend-B16-r2 F2).

The first part needs no database; the round trips need PostgreSQL 16.
"""
import json
from datetime import timedelta

import pytest
from django.apps import apps
from django.db import transaction
from django.utils import timezone

from apps.backup import space_restore_skips as skips
from apps.backup.space_restore_plan import KEPT_LIVE, SpaceArchive, SpaceRestoreError, file_name, restorable_labels


def _archive(root, **tables):
    (root / "tenant").mkdir(parents=True)
    (root / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}), encoding="utf-8")
    for label, rows in tables.items():
        (root / "tenant" / file_name(label.replace("__", "."))).write_text(json.dumps(rows), encoding="utf-8")
    return SpaceArchive(root)


def test_every_reference_that_leaves_the_backup_is_decided():
    """A PROTECT or RESTRICT key says nothing about a row that is already gone: decide it by hand."""
    inside, undecided, outside = {*restorable_labels(), *KEPT_LIVE}, [], set()
    for label in sorted(inside):
        for field in skips._relations(apps.get_model(label)):
            target = field.related_model._meta.label
            assert field.target_field.primary_key, (label, field.name)  # the walk compares primary keys
            if target in inside or target in ("accounts.User", "makerspaces.Makerspace"):
                continue
            outside.add((label, field.name))
            if (label, field.name) not in skips.MISSING_TARGET and skips._by_on_delete(field) == skips.REFUSE:
                undecided.append((label, field.name))
    assert not undecided, f"decide in space_restore_skips.MISSING_TARGET: {undecided}"
    assert skips.MISSING_TARGET.keys() <= outside
    for (label, name), rule in skips.MISSING_TARGET.items():
        assert rule != skips.CLEAR or apps.get_model(label)._meta.get_field(name).null


def test_only_rows_that_will_not_be_there_count_as_missing(monkeypatch, tmp_path):
    session = apps.get_model("presence.PresenceSession")
    asked = {}

    def staying(_space, label, pks, *, replaced):
        asked[label] = (set(pks), replaced)
        return {7} & set(pks)

    monkeypatch.setattr(skips, "_staying", staying)
    registration = apps.get_model("events.EventRegistration")
    archive = _archive(tmp_path / "a", **{
        "events__EventRegistration": [{"pk": 3, "fields": {}}],
        "presence__PresenceSession": [
            {"pk": 1, "fields": {"account_project": 7, "event_registration": 3, "account": 5, "makerspace": 1}},
            {"pk": 2, "fields": {"account_project": 8, "event_registration": 4, "project": None}}]})
    missing = skips.missing_targets(1, archive, [registration, session])
    assert missing == {"makerspaces.AccountProject": {8}, "events.EventRegistration": {4}}
    # A row the backup brings back is never asked about; accounts and spaces have their own rules.
    assert asked == {"makerspaces.AccountProject": ({7, 8}, False), "events.EventRegistration": ({4}, True)}


def _admit(label, fields, missing, refused=None):
    walk = skips.ArchiveSkips(missing, refused)
    return walk, walk.admit(apps.get_model(label), {"pk": 1, "fields": fields})


def test_a_missing_target_follows_the_keys_own_delete_rule():
    walk, row = _admit("presence.PresenceSession", {"account_project": 8, "status": "working"},
                       {"makerspaces.AccountProject": {8}})
    assert row["fields"] == {"account_project": None, "status": "working"}
    assert walk.cleared == {"presence.PresenceSession.account_project": 1}
    walk, row = _admit("card_designs.CardDesign", {"organization": 4}, {"organizations.Organization": {4}})
    assert row is None and walk.counts() == {"card_designs.CardDesign": 1}
    walk, row = _admit("integrations.MessagingConsent", {"endpoint": 4}, {"integrations.NotificationEndpoint": {4}})
    assert row is None


def test_a_required_target_refuses_the_insert_and_is_named_in_the_preview():
    fields, missing = {"organization": 4}, {"organizations.Organization": {4}}
    with pytest.raises(SpaceRestoreError) as caught:
        _admit("id_programmes.IdProgramme", fields, missing)
    assert caught.value.code == "archive_conflict"
    walk, _row = _admit("id_programmes.IdProgramme", fields, missing, refused=[])
    assert walk.refused == [{"model": "id_programmes.IdProgramme", "pk": "1", "field": "organization",
                             "references": "organizations.Organization", "reason": "target_deleted"}]


def test_a_scheduled_message_without_its_proof_comes_back_cancelled():
    missing = {"events.EventBroadcastPreview": {9}}
    _walk, row = _admit("events.EventBroadcast", {"confirmed_preview": 9, "status": "scheduled", "available_at": "x"}, missing)
    assert row["fields"] == {"confirmed_preview": None, "status": "cancelled", "available_at": None}
    _walk, row = _admit("events.EventBroadcast", {"confirmed_preview": 9, "status": "sent", "available_at": "x"}, missing)
    assert row["fields"] == {"confirmed_preview": None, "status": "sent", "available_at": "x"}


@pytest.mark.django_db(transaction=True)
def test_a_project_deleted_since_the_backup_does_not_block_the_restore(monkeypatch, tmp_path):
    from apps.backup.space_restore_apply import apply_space_restore
    from apps.backup.space_restore_preview import compute_preview
    from apps.core.lock_order import lock_makerspace
    from apps.makerspaces.models_account_profile import AccountProfile, AccountProject
    from apps.presence.models import PresenceSession
    from tests.backup.space_restore_helpers import build_space_archive
    from tests.data_export.portable_helpers import make_space, make_user

    monkeypatch.setattr("tests.backup.space_restore_helpers.capture_objects", lambda *args, **kwargs: [])
    space, person, now = make_space("restore-project"), make_user("restore-project-member"), timezone.now()
    profile, _made = AccountProfile.objects.get_or_create(user=person)
    project = AccountProject.objects.create(profile=profile, title="Rover")
    session = PresenceSession.objects.create(member=person, account=person, makerspace=space, account_project=project,
                                             started_at=now, expires_at=now + timedelta(hours=1))
    archive = build_space_archive(space, tmp_path / "archive")
    project.delete()

    preview = compute_preview(space, archive)
    assert not preview["blocked"]
    assert preview["archive_references_cleared"] == {"presence.PresenceSession.account_project": 1}
    with transaction.atomic():
        report = apply_space_restore(lock_makerspace(space.pk, role="lock_only"), archive)
    assert report["archive_references_cleared"] == preview["archive_references_cleared"]
    session.refresh_from_db()
    assert session.account_project_id is None
