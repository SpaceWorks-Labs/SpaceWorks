"""What counts as a lost file in a backup, and when a backup still fails (decisions 2459 and 2460)."""
from io import BytesIO
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from apps.backup import lost_files, storage
from apps.backup.archive_pictures import capture_space_objects
from apps.backup.build_errors import BackupBuildError
from apps.backup.object_ownership import MAIN_COMPONENT, ObjectOwnershipPlan, ObjectReference, ReferencePolicy


def _store(monkeypatch, objects, error="NoSuchKey"):
    """A store that answers like S3: ``objects`` maps a key to the bytes of each successive look."""
    asked = []

    class Client:
        def get_object(self, Bucket, Key):
            asked.append(Key)
            answers = objects.get(Key, [])
            data = answers.pop(0) if answers else None
            if data is None:
                raise ClientError({"Error": {"Code": error}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "GetObject")
            return {"Body": BytesIO(data), "ContentLength": len(data)}

    monkeypatch.setattr(storage, "client", lambda: Client())
    monkeypatch.setattr(storage, "capabilities_for", lambda *_a, **_k: None)
    return asked


def test_only_the_stores_own_no_such_object_counts_as_gone(monkeypatch, tmp_path):
    asked = _store(monkeypatch, {})
    with pytest.raises(storage.BackupObjectMissing):
        storage.download_object("private-bucket", "a.pdf", tmp_path / "a", versioned=False)
    assert asked == ["a.pdf", "staging/a.pdf", "a.pdf"]
    _store(monkeypatch, {}, error="404")  # a proxy's bare 404
    with pytest.raises(storage.BackupStorageError) as failed:
        storage.download_object("private-bucket", "a.pdf", tmp_path / "a", versioned=False)
    assert not isinstance(failed.value, storage.BackupObjectMissing)


def test_a_file_promoted_between_the_two_looks_is_captured(monkeypatch, tmp_path):
    _store(monkeypatch, {"a.pdf": [None, b"promoted"]})
    item = storage.download_object("private-bucket", "a.pdf", tmp_path / "a", versioned=False)
    assert item["size"] == len(b"promoted")


def _capture(errors):
    def capture(_root, object_keys, _modes):
        ((kind, files),) = object_keys.items()
        manifest = []
        for key in files:
            if key in errors:
                raise errors[key]
            manifest.append({"bucket_kind": kind, "key": key})
        return manifest
    return capture


@pytest.mark.parametrize("error", [storage.BackupStorageError("timed out"), storage.BackupVerificationError("hash")])
def test_any_other_storage_error_still_fails_the_backup(tmp_path, error):
    with pytest.raises(type(error)):
        capture_space_objects(tmp_path, {"private": {"a": {}}}, {}, _capture({"a": error}), [])


def test_a_gone_file_is_set_aside_and_the_rest_is_copied(tmp_path):
    lost = []
    manifest, _pictures = capture_space_objects(
        tmp_path, {"private": {"a": {}, "b": {}}}, {}, _capture({"a": storage.BackupObjectMissing("gone")}), lost)
    assert [item["key"] for item in manifest] == ["b"]
    assert [item["key"] for item in lost] == ["a"]


def _account(monkeypatch, held, gone, pictures=(), before=None, answering=("private", "public_image")):
    asked = []

    def require_bucket(kind):
        asked.append(kind)
        if kind not in answering:
            raise storage.BackupStorageError("no answer")

    monkeypatch.setattr(lost_files, "_what_names", lambda *_file, **_but: "finished")
    monkeypatch.setattr(lost_files.pending_uploads, "count", lambda _space=None: 0)
    monkeypatch.setattr(lost_files, "_held_before", lambda _archive: before or {})
    monkeypatch.setattr(storage, "require_bucket", require_bucket)
    manifest = [{"bucket_kind": kind, "key": f"{kind}{number}"} for kind, count in held.items() for number in range(count)]
    absent = [{"bucket_kind": kind, "key": f"gone-{kind}{number}"} for kind, count in gone.items()
              for number in range(count)]
    facts = lost_files.account(SimpleNamespace(scope="platform", makerspace_id=None), manifest, absent, [{"bucket_kind": "public_image", "key": f"picture{number}"}
                                                    for number in range(len(pictures))])
    return facts, asked


@pytest.mark.parametrize("held,gone,fails", [
    ({"private": 0}, {"private": 9}, False),    # all gone, below ten in the bucket
    ({"private": 10}, {"private": 10}, False),  # half, not more
    ({"private": 9}, {"private": 10}, True),
    ({"private": 100}, {"public_image": 30}, True),  # the other bucket does not make up for it
    ({"private": 100}, {"private": 40}, False),
])
def test_the_limit_is_per_bucket(monkeypatch, held, gone, fails):
    if not fails:
        facts, _asked = _account(monkeypatch, held, gone)
        assert lost_files.files_missing({"storage": facts}) == sum(gone.values())
        return
    with pytest.raises(BackupBuildError):
        _account(monkeypatch, held, gone)


def test_pictures_that_are_gone_count_toward_their_bucket(monkeypatch):
    with pytest.raises(BackupBuildError):
        _account(monkeypatch, {"private": 100}, {}, pictures=range(30))


def test_a_picture_a_record_still_names_is_counted_as_lost(monkeypatch):
    facts, _asked = _account(monkeypatch, {"private": 3}, {}, pictures=range(1))
    assert lost_files.files_missing({"storage": facts}) == 1


def test_a_removed_project_picture_the_old_row_still_names_is_no_loss(monkeypatch):
    class Rows:
        def values(self, *_fields):
            return [{"pk": 1}]

    old_row = SimpleNamespace(_meta=SimpleNamespace(label="makerspaces.MemberProject"))
    monkeypatch.setattr(lost_files, "_naming", lambda *_file: [(old_row, Rows())])
    assert lost_files._what_names("public_image", "a.jpg", but=("makerspaces.MemberProject",)) == ""
    assert lost_files._what_names("public_image", "a.jpg") == "finished"


def test_a_small_loss_is_believed_only_if_the_bucket_answers(monkeypatch):
    facts, asked = _account(monkeypatch, {}, {"private": 1})
    assert asked == ["private"] and (lost_files.files_missing({"storage": facts}), lost_files.files_total({"storage": facts})) == (1, 1)
    with pytest.raises(storage.BackupStorageError):
        _account(monkeypatch, {}, {"private": 1}, answering=())


def test_a_bucket_that_held_files_before_and_has_none_now_is_named(monkeypatch):
    facts, _asked = _account(monkeypatch, {"private": 3}, {"public_image": 2}, before={"public_image": 2})
    assert facts["all_gone_buckets"] == ["public_image"]
    facts, _asked = _account(monkeypatch, {"private": 3}, {"public_image": 2})
    assert "all_gone_buckets" not in facts


def test_a_component_is_bound_without_the_lost_file(tmp_path):
    reference = ObjectReference("private", "lost.pdf", "site", MAIN_COMPONENT, None, "inventory",
                                ReferencePolicy.CANONICAL.value, None)
    with pytest.raises(BackupBuildError):
        ObjectOwnershipPlan([reference]).bind_component(MAIN_COMPONENT, tmp_path, [])
    ObjectOwnershipPlan([reference]).bind_component(MAIN_COMPONENT, tmp_path, [], lost={("private", "lost.pdf")})


@pytest.mark.django_db(transaction=True)
def test_an_upload_never_finished_is_not_a_loss(monkeypatch):
    from apps.evidence.models import EvidencePhoto
    from tests.backup.space_restore_helpers import make_user, seed_space
    from tests.encryption.conftest import enabled_encryption

    with enabled_encryption():
        member = make_user("upload-member")
        space, _request = seed_space("upload-space", member)
        rows = {"never.jpg": "unconsumed", "lost.jpg": "consumed", "old.jpg": "legacy_unknown"}
        for key, state in rows.items():
            EvidencePhoto.objects.create(makerspace=space, evidence_type="issue", object_key=key,
                                         uploaded_by=member, consumption_state=state)
        monkeypatch.setattr(storage, "require_bucket", lambda _kind: None)
        absent = [{"bucket_kind": "private", "key": key, "reason": "not in the store"}
                  for key in (*rows, "no-record-any-more.jpg")]
        facts = lost_files.account(SimpleNamespace(scope="makerspace", makerspace_id=space.pk, pk=None), [], absent)

    assert sorted(item["key"] for item in facts["not_captured"]) == ["lost.jpg", "old.jpg"]
    assert [item["key"] for item in facts["never_uploaded"]] == ["never.jpg"]
