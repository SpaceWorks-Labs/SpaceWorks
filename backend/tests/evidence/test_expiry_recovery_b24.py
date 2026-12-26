"""backend-B24-r3 F1 F2 (decision 2284): an expiry that did not finish is settled everywhere, and never by deleting."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError
from django.utils import timezone

from apps.evidence import receipt_recovery, services_retention, storage
from apps.evidence.models import EvidenceObjectRetentionState, EvidencePhoto, EvidenceUploadFinalization
from apps.storage_capabilities import CapabilityError

FINAL = "evidence/1/issue/abc"
STAGED = "staging/" + FINAL


ACCEPTED = datetime(2026, 12, 20, tzinfo=UTC)


def _head(size=7, day=1):
    return {"ContentLength": size, "LastModified": datetime(2026, 12, day, tzinfo=UTC)}


class Bucket:
    """Only reads and writes exist: any delete call is an AttributeError."""

    def __init__(self, current=(), versions=(), listing=True):
        # A plain key is the accepted file: the recorded size, stored before the acceptance.
        self.current = current if isinstance(current, dict) else dict.fromkeys(current, _head())
        self.versions, self.listing, self.copies = list(versions), listing, []

    def list_object_versions(self, *, Prefix, **_):
        if not self.listing:
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "ListObjectVersions")
        return {"Versions": [row for row in self.versions if row["Key"].startswith(Prefix)],
                "DeleteMarkers": [{"Key": Prefix, "VersionId": "marker"}]}


def _use(monkeypatch, bucket):
    monkeypatch.setattr(storage, "_client", lambda: bucket)
    monkeypatch.setattr(storage, "deletion_contract", lambda client, name: False)
    monkeypatch.setattr(storage, "object_exists", lambda key: key in bucket.current)
    monkeypatch.setattr(storage, "object_head", lambda key: bucket.current.get(key))
    monkeypatch.setattr(storage, "copy_object",
                        lambda source, dest, version_id=None, exact_bytes=None: bucket.copies.append((source, dest, version_id)))


def _version(key, version, day, size=7):
    return {"Key": key, "VersionId": version, "LastModified": datetime(2026, 12, day, tzinfo=UTC), "Size": size}


def _photo(state="consumed", **record):
    record = {"status": "finalized", "size_bytes": 7, "updated_at": ACCEPTED, **record}
    return SimpleNamespace(object_key=FINAL, consumption_state=state, upload_finalization=SimpleNamespace(**record))


@pytest.mark.parametrize("bucket,state,kept,copies", [
    (Bucket({FINAL}), "consumed", True, []),
    (Bucket({STAGED}), "consumed", True, [(STAGED, FINAL, None)]),
    (Bucket({STAGED}), "unconsumed", True, []),  # nobody attached it: its later promotion must stay possible
    (Bucket(versions=[_version(FINAL, "old", 1), _version(FINAL, "new", 2), _version(FINAL + "x", "other", 3)]),
     "legacy_unknown", True, [(FINAL, FINAL, "new")]),
    (Bucket(versions=[_version(STAGED, "s", 1)]), "consumed", True, [(STAGED, FINAL, "s")]),
    (Bucket(versions=[_version(STAGED, "s", 1)]), "unconsumed", True, [(STAGED, STAGED, "s")]),
    (Bucket(), "consumed", False, []),
    # The accepted file wins over a second upload that was left on the staging key.
    (Bucket({STAGED}, [_version(FINAL, "old", 1)]), "consumed", True, [(FINAL, FINAL, "old")]),
    (Bucket({STAGED: _head(day=25)}, [_version(STAGED, "late", 25), _version(STAGED, "first", 1)]),
     "consumed", True, [(STAGED, FINAL, "first")]),
])
def test_any_file_left_is_kept_or_copied_back(monkeypatch, bucket, state, kept, copies):
    _use(monkeypatch, bucket)
    assert receipt_recovery._file_is_there(_photo(state)) is kept
    assert bucket.copies == copies


@pytest.mark.parametrize("current,versions,record", [
    ({STAGED: _head(size=8)}, [], {}),
    ({STAGED: _head(day=25)}, [], {}),
    ({STAGED: _head()}, [], {"status": "pending"}),
    ({STAGED: _head()}, [], {"size_bytes": None}),
    ({}, [_version(STAGED, "late", 25)], {}),
])
@pytest.mark.parametrize("state", ["consumed", "legacy_unknown"])
def test_a_staging_file_that_is_not_proven_never_becomes_the_photo(monkeypatch, current, versions, record, state):
    bucket = Bucket(current, versions)
    _use(monkeypatch, bucket)
    with pytest.raises(storage.EvidenceObjectValidationError) as caught:
        receipt_recovery._file_is_there(_photo(state, **record))
    assert receipt_recovery._refusal(caught.value) == "not_accepted"
    assert bucket.copies == []


def test_a_photo_without_an_acceptance_record_proves_nothing(monkeypatch):
    bucket = Bucket({STAGED})
    _use(monkeypatch, bucket)
    photo = SimpleNamespace(object_key=FINAL, consumption_state="legacy_unknown")
    with pytest.raises(storage.EvidenceObjectValidationError):
        receipt_recovery._file_is_there(photo)


@pytest.mark.parametrize("status,state,head,shown", [
    ("expiring", "consumed", _head(), True),
    ("expiring", "consumed", _head(day=25), False),
    ("expiring", "legacy_unknown", _head(size=8), False),
    ("expiring", "unconsumed", _head(day=25), True),  # nobody accepted it yet, and nobody claims so
    ("unusable", "consumed", _head(day=25), True),  # answered before the storage is asked
    (None, "consumed", _head(day=25), True),
])
def test_readers_ask_for_the_same_proof(monkeypatch, status, state, head, shown):
    _use(monkeypatch, Bucket({STAGED: head}))
    photo = _photo(state)
    if status:
        photo.object_retention_state = SimpleNamespace(status=status)
    assert receipt_recovery.staging_may_be_shown(photo) is shown


@pytest.mark.django_db
def test_the_evidence_link_never_serves_an_unproven_staging_file(lab, monkeypatch):
    from tests.test_evidence import authenticated_client, detail_url
    photo = _stuck(lab, "unproven")
    _use(monkeypatch, Bucket({storage.staging_key(photo.object_key)}))
    monkeypatch.setattr("apps.evidence.views.object_exists", lambda key: key == storage.staging_key(photo.object_key))
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", lambda *_: pytest.fail("no link may be signed"))
    answer = authenticated_client(lab[1]).get(detail_url(photo))
    assert (answer.status_code, answer.json()["code"]) == (409, "evidence_unusable")


def test_an_unreadable_history_is_never_taken_for_an_empty_one(monkeypatch):
    _use(monkeypatch, Bucket(listing=False))
    with pytest.raises(storage.StorageUnavailable):
        receipt_recovery._file_is_there(_photo())


def test_a_never_versioned_bucket_needs_no_listing(monkeypatch):
    _use(monkeypatch, Bucket(listing=False))
    monkeypatch.setattr(storage, "deletion_contract", lambda client, name: True)
    assert receipt_recovery._file_is_there(_photo()) is False


def test_the_chosen_version_is_the_one_that_is_read(monkeypatch):
    from apps.storage_capabilities import promotion
    asked = []

    class Client:
        def head_object(self, **params):
            asked.append(params)
            return {"ContentLength": 3, "VersionId": "newer"}

        def get_object(self, **params):
            asked.append(params)
            raise ClientError({"Error": {"Code": "stop"}}, "GetObject")

    monkeypatch.setattr(promotion, "require_capability", lambda *args: None)
    with pytest.raises(ClientError):
        promotion.promote(Client(), source_bucket="b", source_key=FINAL, destination_bucket="b",
                          destination_key=FINAL, max_bytes=9, source_version="v1")
    assert asked == [{"Bucket": "b", "Key": FINAL, "VersionId": "v1"}] * 2


@pytest.mark.parametrize("enabled,dry_run,called", [(False, False, 1), (True, False, 1), (False, True, 0)])
def test_the_sweep_settles_first_whatever_the_switch_says(monkeypatch, settings, enabled, dry_run, called):
    class Stop(Exception):
        pass

    def stop(**_):
        raise Stop

    calls = []
    settings.EVIDENCE_OBJECT_EXPIRY_ENABLED = enabled
    monkeypatch.setattr(services_retention, "recover_interrupted_expiries", lambda *, now: calls.append(now))
    monkeypatch.setattr(services_retention.DeploymentRecoveryState.objects, "filter", stop)
    try:
        services_retention.sweep_evidence_retention(dry_run=dry_run)
    except Stop:
        pass
    assert len(calls) == called


def _wrapped(cause):
    error = storage.StorageUnavailable()
    error.__cause__ = cause
    return error


@pytest.mark.parametrize("error,reason", [
    (storage.EvidenceObjectValidationError("invalid_image", "no"), "invalid_image"),
    (_wrapped(CapabilityError("storage_promotion_size_invalid")), "size_invalid"),
    (_wrapped(CapabilityError("storage_final_already_exists")), None),
    (_wrapped(OSError("down")), None),
    (storage.StorageUnavailable(), None),
])
def test_only_a_file_that_failed_a_check_counts_as_refused(error, reason):
    assert receipt_recovery._refusal(error) == reason


def test_an_oversized_file_is_told_from_an_unreachable_store(monkeypatch):
    """Through the real copy: the storage layer's size refusal arrives wrapped."""
    class Client:
        def head_object(self, **_):
            return {"ContentLength": 10 ** 12, "VersionId": "v"}

    monkeypatch.setattr(storage, "_client", Client)
    monkeypatch.setattr("apps.storage_capabilities.promotion.require_capability", lambda *args: None)
    with pytest.raises(storage.StorageUnavailable) as caught:
        storage.copy_object(STAGED, FINAL)
    assert receipt_recovery._refusal(caught.value) == "size_invalid"


@pytest.mark.parametrize("stored,content,reason", [
    (20, "image/png", None), (19, "image/png", "size_changed"), (21, "image/png", "size_invalid"),
    (20, "text/html", "invalid_image"),
])
def test_an_accepted_file_stays_good_under_a_lower_limit(monkeypatch, settings, stored, content, reason):
    """Decision 2309: the recorded size counts, not today's limit; the image check stays."""
    _restore_a_hidden_final_file(monkeypatch, settings, stored, content, reason, SimpleNamespace(
        status="finalized", size_bytes=20, updated_at=timezone.now()))


@pytest.mark.parametrize("content,reason", [("image/png", None), ("text/html", "invalid_image")])
@pytest.mark.parametrize("record", [None, SimpleNamespace(status="pending", size_bytes=None, updated_at=None)])
def test_an_accepted_file_without_a_recorded_size_stays_good_too(monkeypatch, settings, content, reason, record):
    """backend-B24-r5 F1: photos from before the records, and photos of a moved space."""
    _restore_a_hidden_final_file(monkeypatch, settings, 20, content, reason, record)


def _restore_a_hidden_final_file(monkeypatch, settings, stored, content, reason, record):
    import io
    copied = []

    def promote(client, *, max_bytes, validate, **_):
        if stored > max_bytes:
            raise CapabilityError("storage_promotion_size_invalid")
        validate(io.BytesIO(b"x" * stored), stored)
        copied.append(stored)

    settings.EVIDENCE_MAX_BYTES = 10
    settings.EVIDENCE_ALLOWED_MIME = ["image/png"]
    monkeypatch.setattr(storage, "_client", lambda: None)
    monkeypatch.setattr(storage, "promote", promote)
    monkeypatch.setattr(storage, "detect_mime_for_key", lambda key, data: content)
    monkeypatch.setattr(storage, "object_exists", lambda key: False)
    monkeypatch.setattr(storage, "newest_version", lambda key, **_: {"VersionId": "v1", "Size": stored} if key == FINAL else None)
    photo = SimpleNamespace(object_key=FINAL, consumption_state="consumed", upload_finalization=record)
    if reason is None:
        assert receipt_recovery._file_is_there(photo) is True
        assert copied == [20]
        return
    with pytest.raises(Exception) as caught:
        receipt_recovery._file_is_there(photo)
    assert receipt_recovery._refusal(caught.value) == reason
    assert copied == []


def test_backups_go_on_without_an_unusable_file():
    from apps.backup.object_reference_retention import evidence_projection
    assert evidence_projection({"object_retention_state__status": "unusable"}, None).capture is False


def test_staff_read_why_a_file_cannot_be_used():
    from apps.evidence.admin import EvidencePhotoAdmin
    from apps.evidence.responses import unusable_response
    state = SimpleNamespace(status="unusable", last_error="invalid_image")
    answer = unusable_response(state.last_error)
    assert (answer.status_code, answer.data["code"]) == (409, "evidence_unusable")
    assert "not a valid image" in answer.data["detail"]
    photo = SimpleNamespace(object_retention_state=state)
    assert EvidencePhotoAdmin._expired_label(photo) == "Unusable: invalid_image"


@pytest.fixture
def lab(settings, monkeypatch):
    from apps.backup.models import DeploymentRecoveryState
    from tests.evidence.test_object_retention import make_manager, make_space
    settings.EVIDENCE_OBJECT_EXPIRY_ENABLED = False
    settings.EVIDENCE_OBJECT_RETENTION_DAYS = 30
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": DeploymentRecoveryState.Mode.NORMAL})
    monkeypatch.setattr(storage, "delete_object_strict", lambda *a, **k: pytest.fail("the recovery deleted a file"))
    space = make_space("b24-recovery")
    return space, make_manager("b24-recovery-manager", space)


def _stuck(lab, name):
    from tests.evidence.test_object_retention import make_photo
    photo = make_photo(*lab, key=f"evidence/{lab[0].pk}/issue/{name}")
    EvidenceObjectRetentionState.objects.create(evidence=photo, status="expiring")
    return photo


def _collect(space):
    from apps.backup.archive_objects import _collect_evidence_objects
    _collect_evidence_objects(EvidencePhoto.objects.filter(makerspace=space), {"private": {}}, space.pk)


@pytest.mark.django_db
@pytest.mark.parametrize("archived", [False, True])
def test_a_backup_is_possible_again_with_expiry_off(lab, monkeypatch, archived):
    from apps.audit.models import AuditLog
    from apps.backup.storage import BackupStorageError
    from apps.makerspaces.models import Makerspace
    kept, gone = _stuck(lab, "kept"), _stuck(lab, "gone")
    if archived:
        Makerspace.objects.filter(pk=lab[0].pk).update(archived_at=timezone.now())
    bucket = Bucket({kept.object_key})
    _use(monkeypatch, bucket)
    with pytest.raises(BackupStorageError):
        _collect(lab[0])
    services_retention.sweep_evidence_retention(dry_run=True)
    assert EvidenceObjectRetentionState.objects.filter(status="expiring").count() == 2
    services_retention.sweep_evidence_retention()
    assert not EvidenceObjectRetentionState.objects.filter(evidence=kept).exists()
    assert EvidenceObjectRetentionState.objects.get(evidence=gone).status == "expired"
    assert EvidencePhoto.objects.filter(pk__in=[kept.pk, gone.pk]).count() == 2
    assert AuditLog.objects.filter(action="evidence.receipt_expiry_cancelled", target_id=str(kept.pk)).count() == 1
    _collect(lab[0])


@pytest.mark.django_db
def test_a_photo_the_running_sweep_may_expire_is_left_to_it(lab, monkeypatch, settings):
    settings.EVIDENCE_OBJECT_EXPIRY_ENABLED = True
    photo = _stuck(lab, "due")
    _use(monkeypatch, Bucket({photo.object_key}))
    now = timezone.now()
    assert receipt_recovery.recover_interrupted_expiries(now=now + timedelta(days=31)) == 0
    assert receipt_recovery.recover_interrupted_expiries(now=now) == 1  # not due any more: it lives on


@pytest.mark.django_db
def test_a_failing_release_does_not_stop_the_next_file(lab, monkeypatch):
    broken, fine = _stuck(lab, "broken"), _stuck(lab, "fine")
    _use(monkeypatch, Bucket({fine.object_key}))

    def exists(key):
        if key == broken.object_key:
            raise storage.StorageUnavailable
        return key == fine.object_key

    def release(claim, exc):
        raise RuntimeError("no database")

    monkeypatch.setattr(storage, "object_exists", exists)
    monkeypatch.setattr(services_retention, "_release", release)
    assert receipt_recovery.recover_interrupted_expiries(now=timezone.now()) == 1
    assert list(EvidenceObjectRetentionState.objects.values_list("evidence_id", flat=True)) == [broken.pk]


@pytest.mark.django_db
def test_a_photo_abandoned_cleanup_owns_is_not_touched(lab, monkeypatch):
    photo = _stuck(lab, "cleaning")
    EvidenceObjectRetentionState.objects.update(status="cleaning")
    _use(monkeypatch, Bucket({photo.object_key}))
    assert receipt_recovery.recover_interrupted_expiries(now=timezone.now()) == 0


@pytest.mark.django_db
def test_a_refused_file_ends_unusable_after_three_tries_and_blocks_nothing(lab, monkeypatch, tmp_path):
    from apps.audit.models import AuditLog
    from apps.backup.storage import BackupStorageError
    from apps.tenant_migration.object_export import capture_tenant_objects
    from tests.test_evidence import authenticated_client, detail_url
    photo = _stuck(lab, "refused")
    EvidenceUploadFinalization.objects.create(evidence=photo, status="finalized", size_bytes=7, content_type="image/jpeg")
    bucket = Bucket({storage.staging_key(photo.object_key)})
    _use(monkeypatch, bucket)

    def refuse(*args, **kwargs):
        raise storage.EvidenceObjectValidationError("invalid_image", "no")

    monkeypatch.setattr(storage, "copy_object", refuse)
    for _ in range(2):
        receipt_recovery.recover_interrupted_expiries(now=timezone.now())
        with pytest.raises(BackupStorageError):
            _collect(lab[0])
    receipt_recovery.recover_interrupted_expiries(now=timezone.now())
    state = EvidenceObjectRetentionState.objects.get(evidence=photo)
    assert (state.status, state.last_error, state.claim_token) == ("unusable", "invalid_image", None)
    assert set(bucket.current) == {storage.staging_key(photo.object_key)}
    assert AuditLog.objects.get(action="evidence.file_unusable").meta["reason"] == "invalid_image"
    _collect(lab[0])
    modes = {"private": "versioned", "public_image": "versioned"}
    record, = capture_tenant_objects(tmp_path, lab[0], modes)
    assert (record["source_key"], record["retention_state"], record["size"]) == (photo.object_key, "expired", 0)
    answer = authenticated_client(lab[1]).get(detail_url(photo))
    assert (answer.status_code, answer.json()["code"]) == (409, "evidence_unusable")


@pytest.mark.django_db
def test_an_unreachable_store_is_tried_for_ever(lab, monkeypatch):
    photo = _stuck(lab, "down")
    _use(monkeypatch, Bucket())
    monkeypatch.setattr(storage, "object_exists", lambda key: (_ for _ in ()).throw(storage.StorageUnavailable()))
    for _ in range(5):
        receipt_recovery.recover_interrupted_expiries(now=timezone.now())
    assert EvidenceObjectRetentionState.objects.get(evidence=photo).status == "expiring"


@pytest.mark.django_db
def test_failing_files_of_one_space_never_hold_up_the_next_space(lab, monkeypatch):
    from django.core.cache import cache
    from tests.evidence.test_object_retention import make_manager, make_space
    cache.clear()
    monkeypatch.setattr(receipt_recovery, "LIMIT", 1)
    later = make_space("b24-later")
    broken, fine = _stuck(lab, "broken"), _stuck((later, make_manager("b24-later-manager", later)), "fine")

    def exists(key):
        if key.endswith("broken"):
            raise storage.StorageUnavailable
        return key == fine.object_key

    _use(monkeypatch, Bucket())
    monkeypatch.setattr(storage, "object_exists", exists)
    receipt_recovery.recover_interrupted_expiries(now=timezone.now())
    receipt_recovery.recover_interrupted_expiries(now=timezone.now())
    assert list(EvidenceObjectRetentionState.objects.values_list("evidence_id", flat=True)) == [broken.pk]


@pytest.mark.django_db
def test_an_old_photo_over_todays_limit_is_live_again(lab, monkeypatch, settings):
    """backend-B24-r5 F1 through the whole step: no record, a hidden final file, a lowered limit."""
    photo = _stuck(lab, "old")
    settings.EVIDENCE_MAX_BYTES = 10
    copied = []
    monkeypatch.setattr(storage, "object_exists", lambda key: False)
    monkeypatch.setattr(storage, "newest_version", lambda key, **_: {"VersionId": "v1", "Size": 20})
    monkeypatch.setattr(storage, "copy_object", lambda *args, **options: copied.append(options))
    assert receipt_recovery.recover_interrupted_expiries(now=timezone.now()) == 1
    assert copied == [{"version_id": "v1", "exact_bytes": 20}]
    assert not EvidenceObjectRetentionState.objects.filter(evidence=photo).exists()
