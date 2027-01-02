"""After a purge the upload clean-up leaves a file that somebody else still names (servability-r4 F1)."""
from unittest.mock import create_autospec
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.evidence.models import EvidencePhoto
from apps.makerspaces import purge_object_references, storage_reservation_cleanup, storage_reservation_uploads
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from apps.tenant_rls.context import Binding, bind, current, tenant_context
from tests.purge_store_helpers import StoreClient

KEY, STAGED = "member/7/face.png", "staging/public-images/member/7/face.png"
EVERY_FILE = {("files", STAGED), ("pictures", KEY)}

REAL_LOCK_SPACE = storage_reservation_uploads._lock_space  # read before any case replaces it


@pytest.fixture
def claim(monkeypatch, settings):
    """The real `_claim_upload` over one expired receipt of space 7, without a database."""
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "files", "pictures"
    settings.AWS_S3_ENDPOINT_URL = "http://store"
    now = timezone.now()

    def run(*, converted=True, space=None, released=False, held=None):
        row = StorageQuotaReservation(
            pk=1, makerspace_id=7, object_key=KEY, final_key=KEY, staging_key=STAGED, bucket="files",
            final_bucket="pictures", storage_endpoint="http://store", size_bytes=1, converted=converted, released=released,
            expires_at=now - timedelta(days=1))
        found = SimpleNamespace(get=lambda **_kw: row)
        nobody = SimpleNamespace(filter=lambda **_kw: SimpleNamespace(first=lambda: None))
        monkeypatch.setattr(StorageQuotaReservation, "save", lambda self, **_kw: None)
        monkeypatch.setattr(StorageQuotaReservation, "objects", SimpleNamespace(
            get=found.get, select_for_update=lambda: found,
            extra=lambda **_kw: SimpleNamespace(get=lambda **_kw: SimpleNamespace(claim_version="1"))))
        monkeypatch.setattr(EvidencePhoto, "objects", SimpleNamespace(select_for_update=lambda **_kw: nobody))
        monkeypatch.setattr(storage_reservation_uploads, "_lock_space", create_autospec(REAL_LOCK_SPACE, side_effect=lambda *_args, **_kw: space))
        return storage_reservation_uploads._claim_upload.__wrapped__(1, now=now, cancel=False, held=held)

    return run


def _named(monkeypatch, *pairs):
    monkeypatch.setattr(purge_object_references, "named_query",
                        lambda kind, keys: [key for key in keys if (kind, key) in pairs])


@pytest.mark.parametrize("converted", [True, False])
def test_a_named_file_of_a_purged_space_stays(claim, monkeypatch, converted):
    _named(monkeypatch, ("public_image", KEY))
    row, _version, keys = claim(converted=converted)
    assert ("pictures", KEY) not in keys
    assert row.cleaning  # the receipt goes on, so a later recheck asks again


@pytest.mark.parametrize("converted", [True, False])
def test_a_free_file_of_a_purged_space_goes(claim, monkeypatch, converted):
    _named(monkeypatch)
    assert claim(converted=converted)[2] == EVERY_FILE


def test_the_question_sees_past_the_scope_of_the_sweep(claim, monkeypatch):
    """The sweep binds itself to the purged space, which hides the row of the other space."""
    monkeypatch.setattr(purge_object_references, "named_query",
                        lambda _kind, keys: [key for key in keys if key == KEY and current().capability])
    with tenant_context(7):
        assert ("pictures", KEY) not in claim()[2]


def test_no_answer_never_means_free(claim, monkeypatch):
    _named(monkeypatch)
    with bind(Binding(label="broken")), pytest.raises(purge_object_references.ObjectUseUnknown):
        claim()


def test_a_living_space_is_not_asked(claim, monkeypatch):
    """Its own import journal names its files, so the question would keep an abandoned upload for ever."""
    monkeypatch.setattr(purge_object_references, "named_query", lambda *_args: pytest.fail("asked"))
    assert claim(space=object())[2] == {("files", STAGED)}
    assert claim(space=object(), converted=False)[2] == EVERY_FILE


def test_the_sweep_asks_once_for_all_purged_spaces(monkeypatch, settings):
    """servability-r4 L2: such receipts never end, and each question reads up to 47 columns."""
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "files", "pictures"
    asked = []
    monkeypatch.setattr(purge_object_references, "named_query", lambda kind, keys: asked.append(kind) or ["7.png"])
    monkeypatch.setattr(StorageQuotaReservation, "objects", SimpleNamespace(filter=lambda **_kw: SimpleNamespace(
        values_list=lambda *_names: [("files", f"staging/{pk}.png", "pictures", f"{pk}.png", f"{pk}.png")
                                     for pk in range(100)])))
    assert storage_reservation_cleanup._held_by_others(range(100)) == {("pictures", "7.png"), ("files", "staging/7.png")}
    assert sorted(asked) == ["private", "public_image"]
    with bind(Binding(label="broken")):
        assert storage_reservation_cleanup._held_by_others([1]) is None  # then each receipt asks for itself


def test_a_recheck_uses_the_answer_of_the_sweep_and_a_first_delete_does_not(claim, monkeypatch):
    held = {("pictures", KEY)}
    monkeypatch.setattr(purge_object_references, "named_query", lambda *_args: pytest.fail("asked"))
    assert claim(released=True, held=held)[2] == {("files", STAGED)}
    assert claim(released=True, held=set())[2] == EVERY_FILE
    _named(monkeypatch, ("public_image", KEY))
    assert ("pictures", KEY) not in claim(released=False, held=set())[2]


@pytest.mark.parametrize("back, named, deleted", [
    (False, True, set()), (True, True, set()), (True, False, {("pictures", KEY)})])
def test_a_recheck_asks_again_for_a_file_that_came_back(monkeypatch, settings, back, named, deleted):
    """Where nothing is stored nothing is deleted or asked, so an upload that lands right then keeps its file."""
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "files", "pictures"
    asked, gone = [], set()
    monkeypatch.setattr(purge_object_references, "named_query", lambda kind, keys: asked.append(kind) or (
        [KEY] if named and kind == "public_image" else []))
    monkeypatch.setattr(storage_reservation_uploads, "_claim_upload", lambda *_args, **_kw: (
        StorageQuotaReservation(pk=1, released=True), "1", set(EVERY_FILE)))
    monkeypatch.setattr(storage_reservation_uploads, "_finish_upload", lambda *_args: None)
    monkeypatch.setattr("apps.evidence.storage._client", lambda: StoreClient({("pictures", KEY)} if back else ()))
    monkeypatch.setattr("apps.object_storage.delete_all_versions", lambda _client, *, bucket, key, **_more: (
        gone.add((bucket, key)), SimpleNamespace(absence_confirmed=True))[1])
    assert storage_reservation_uploads.cleanup_upload(1, held=set())
    assert gone == deleted and bool(asked) is back


@pytest.mark.parametrize("alive", [True, False])
def test_a_living_space_is_locked_for_writing_and_a_purged_one_is_not(monkeypatch, alive):
    """Write admission refuses a space without a row, so asking for it always would end the clean-up after a purge."""
    asked, space = [], object() if alive else None
    monkeypatch.setattr(storage_reservation_uploads, "Makerspace", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **_kw: SimpleNamespace(exists=lambda: alive))))
    monkeypatch.setattr(storage_reservation_uploads, "lock_makerspace_rows", lambda ids, **options: (
        asked.append((ids, options)), SimpleNamespace(first=lambda: space))[1])
    assert storage_reservation_uploads._lock_space(7, nowait=True) is space
    (ids, options), = asked
    assert ids == (7,) and options["role"] == ("write" if alive else "lock_only")
    assert options["archived_cleanup"] == (7,) and options["nowait"]
