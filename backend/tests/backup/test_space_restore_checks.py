"""What the preview tells before a restore, and what apply holds to: missing files, loan links, stations."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.backup import space_restore_damage as damage, space_restore_objects as objects
from apps.backup import space_restore_runner as runner, space_restore_services as services, space_restore_staging
from apps.backup import tasks_space_restore
from apps.backup.models import MakerspaceRestoreOperation as Op
from apps.backup.space_restore_checks import stations_to_set_up
from apps.backup.space_restore_plan import SpaceArchive, SpaceRestoreError, file_name
from apps.backup.space_restore_preview import compute_preview
from apps.events.models import Event, EventLoanContext, EventOrder, EventOrderLine, EventRegistration
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import source_gate
from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
from tests.backup.test_person_projection import _restore
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)

NOTHING_SKIPPED = SimpleNamespace(skipped={})


@pytest.fixture
def store(monkeypatch):
    """The keys the store holds intact; nothing is intact unless a test says so."""
    intact = set()
    for module in (damage, objects):
        monkeypatch.setattr(module, "stored_matches", lambda kind, key, _sha: key in intact)
    return intact


def _one_damaged_file(tmp_path, name):
    space, _request = seed_space(name, make_user(f"{name}-member"))
    archive = build_space_archive(space, tmp_path / "archive")
    (item,) = archive.objects()
    archive.object_path(item).write_bytes(b"not the file")
    return space, archive, item


def test_a_file_lost_in_backup_and_store_needs_the_tick_and_the_audit_names_the_number(tmp_path, monkeypatch, store):
    with enabled_encryption():
        space, archive, item = _one_damaged_file(tmp_path, "lost-file")
        preview = compute_preview(space, archive)
        found = preview["damaged_files"]
        assert not preview["blocked"] and found["count"] == 1 and found["names"] == [item["key"]]
        assert [(row["count"], len(row["first"])) for row in found["records"]] == [(1, 1)]
        assert found["missing"] == found["tolerated"] == [[item["bucket_kind"], item["key"]]]

        monkeypatch.setattr(services, "_require_superadmin", lambda _actor: None)
        monkeypatch.setattr(tasks_space_restore, "dispatch_apply", lambda _op: None)
        op = Op.objects.create(makerspace=space, stage=Op.Stage.PREVIEW_READY, preview=preview)
        with pytest.raises(ValidationError) as refused:
            services.confirm_restore(None, op, space.slug)
        assert refused.value.detail["code"] == "missing_files_not_accepted"
        assert Op.objects.get(pk=op.pk).stage == Op.Stage.PREVIEW_READY

        services.confirm_restore(None, op, space.slug, without_missing_files=True)
        entry = AuditLog.objects.get(action="backup.space_restore_confirmed")
        assert entry.meta["files_missing"] == 1
        # The copy goes on without it and uploads nothing in its place.
        result = objects.restore_objects(archive, op.pk, tolerated=found["tolerated"])
        assert result["objects_restored"] == 0 and result["objects_verified"] == 0
        with pytest.raises(SpaceRestoreError):
            objects.restore_objects(archive, op.pk)


def test_a_file_the_store_holds_intact_or_no_record_needs_is_not_missing(tmp_path, store):
    with enabled_encryption():
        space, archive, item = _one_damaged_file(tmp_path, "kept-file")
        lost = damage.damaged_files(space, archive, NOTHING_SKIPPED)
        (label,) = [row["label"] for row in lost["records"]]
        store.add(item["key"])
        intact = damage.damaged_files(space, archive, NOTHING_SKIPPED)
        assert intact["count"] == 0 and intact["records"] == [] and intact["tolerated"] == lost["tolerated"]
        assert objects.restore_objects(archive, "op", tolerated=intact["tolerated"])["objects_verified"] == 1

        store.clear()
        model_pks = {Makerspace._meta.pk.to_python(row["pk"]) for row in archive.rows(label)}
        unneeded = damage.damaged_files(space, archive, SimpleNamespace(skipped={label: model_pks}))
        assert unneeded["count"] == 0 and unneeded["tolerated"] == lost["tolerated"]


def test_a_file_a_backup_could_not_capture_needs_the_tick_too(tmp_path, monkeypatch):
    with enabled_encryption():
        space, _request = seed_space("never-captured", make_user("never-captured-member"))
        archive = build_space_archive(space, tmp_path / "archive")
        (item,) = archive.objects()
        archive.manifest["storage"] = {"objects": [], "not_captured": [
            {"bucket_kind": item["bucket_kind"], "key": item["key"], "reason": "not in the store"}]}
        monkeypatch.setattr(damage.object_storage, "object_exists", lambda *_file: False)
        assert damage.damaged_files(space, archive, NOTHING_SKIPPED)["count"] == 1
        monkeypatch.setattr(damage.object_storage, "object_exists", lambda *_file: True)  # it is back
        assert damage.damaged_files(space, archive, NOTHING_SKIPPED)["count"] == 0


def test_more_lost_than_accepted_is_refused_before_the_space_is_closed(tmp_path, monkeypatch, store):
    with enabled_encryption():
        space, archive, _item = _one_damaged_file(tmp_path, "more-lost")
        closed = []

        @contextmanager
        def opened(*_args):
            yield archive

        monkeypatch.setattr(space_restore_staging, "opened_space_archive", opened)
        monkeypatch.setattr(source_gate, "quiesced_snapshot", lambda *_a, **_kw: closed.append(True))
        op = SimpleNamespace(makerspace=space, archive=None, pk=1, confirmed_by=None, preview={})
        with pytest.raises(SpaceRestoreError) as refused:
            runner._apply_and_restore_objects(op)
        assert refused.value.code == "archive_files_damaged" and not closed


def test_inside_the_closed_space_only_presence_and_size_are_checked(tmp_path):
    with enabled_encryption():
        space, archive, item = _one_damaged_file(tmp_path, "changed-file")
        damage.require_still_there(archive, [[item["bucket_kind"], item["key"]]])
        archive.object_path(item).unlink()
        with pytest.raises(SpaceRestoreError) as refused:
            damage.require_still_there(archive, [])
        assert refused.value.code == "archive_unreadable"


def test_a_backup_whose_records_are_damaged_stays_refused(tmp_path):
    with enabled_encryption():
        space, _request = seed_space("broken-rows", make_user("broken-rows-member"))
        archive = build_space_archive(space, tmp_path / "archive")
        (archive.root / "tenant" / file_name("events.Event")).write_text("[{", encoding="utf-8")
        with pytest.raises(SpaceRestoreError) as refused:
            compute_preview(space, SpaceArchive(archive.root))
        assert refused.value.code == "archive_unreadable"


def test_stations_to_set_up_is_none_without_a_station(tmp_path):
    with enabled_encryption():
        space, _request = seed_space("no-station", make_user("no-station-member"))
        assert stations_to_set_up(space) == 0


def _linked_space(name):
    """A space whose one registration belongs to the borrower of its one request, and a second event."""
    member = make_user(f"link-{name}")
    space, request = seed_space(f"link-{name}", member)
    event = Event.objects.get(makerspace=space)
    later = Event.objects.create(makerspace=space, title="Other", created_by=member, starts_at=event.starts_at,
                                 ends_at=event.ends_at)
    return space, request, event, later, EventRegistration.objects.get(event=event)


def _link(space, request, event, registration):
    return EventLoanContext.objects.create(makerspace=space, request=request, event=event,
                                           participant_registration=registration, active=True)


def _refused(space, archive, link):
    Makerspace.objects.filter(pk=space.pk).update(name="Changed since")
    preview = compute_preview(space, archive)
    assert preview["blocked"] and [(row["model"], row["pk"], row["reason"]) for row in preview["blocking"]] == [
        ("events.EventLoanContext", str(link.pk), "loan_context")]
    with pytest.raises(SpaceRestoreError) as refused:
        _restore(space, archive)
    assert refused.value.code == "loan_context_invalid"
    assert Makerspace.objects.get(pk=space.pk).name == "Changed since"


@pytest.mark.parametrize("stale", ["borrower", "event"])
def test_a_link_of_the_backup_that_does_not_match_is_refused(tmp_path, stale):
    with enabled_encryption():
        space, request, event, later, registration = _linked_space(stale)
        change = {"member": make_user(f"link-other-{stale}")} if stale == "borrower" else {"event": later}
        EventRegistration.objects.filter(pk=registration.pk).update(**change)
        link = _link(space, request, event, registration)
        _refused(space, build_space_archive(space, tmp_path / "archive"), link)


def test_a_link_newer_than_the_backup_does_not_block_and_goes(tmp_path):
    with enabled_encryption():
        space, request, event, later, registration = _linked_space("newer")
        EventRegistration.objects.filter(pk=registration.pk).update(event=later)
        archive = build_space_archive(space, tmp_path / "archive")
        EventRegistration.objects.filter(pk=registration.pk).update(event=event)
        _link(space, request, event, registration)

        assert not compute_preview(space, archive)["blocked"]
        _restore(space, archive)
        assert not EventLoanContext.objects.filter(makerspace=space).exists()


def test_an_older_backup_without_links_keeps_the_live_one_and_checks_it(tmp_path):
    with enabled_encryption():
        space, request, event, later, registration = _linked_space("older")
        EventRegistration.objects.filter(pk=registration.pk).update(event=later)
        archive = build_space_archive(space, tmp_path / "archive")
        (archive.root / "tenant" / file_name("events.EventLoanContext")).unlink()
        EventRegistration.objects.filter(pk=registration.pk).update(event=event)
        link = _link(space, request, event, registration)
        _refused(space, SpaceArchive(archive.root), link)


def test_the_preview_names_what_is_deleted_along_with_an_event(tmp_path):
    with enabled_encryption():
        buyer = make_user("along-buyer")
        space, _request = seed_space("along-space", buyer)
        first = Event.objects.get(makerspace=space)
        archive = build_space_archive(space, tmp_path / "archive")
        event = Event.objects.create(makerspace=space, title="Later", created_by=buyer, starts_at=first.starts_at,
                                     ends_at=first.ends_at)
        order = EventOrder.objects.create(makerspace=space, event=event, buyer=buyer, currency="usd", total=20)
        EventOrderLine.objects.create(order=order, kind="ticket", label="Entry", quantity=1, unit_amount=20,
                                      line_total=20)

        named = {row["label"]: row["count"] for row in compute_preview(space, archive)["also_deleted"]}
        assert named == {"events.EventOrder": 1, "events.EventOrderLine": 1}
