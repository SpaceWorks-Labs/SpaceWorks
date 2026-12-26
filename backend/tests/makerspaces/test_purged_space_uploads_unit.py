"""After a purge the upload clean-up leaves a file that somebody else still names (servability-r4 F1)."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.evidence.models import EvidencePhoto
from apps.makerspaces import purge_object_references, storage_reservation_uploads
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from apps.tenant_rls.context import Binding, bind, current, tenant_context

KEY, STAGED = "member/7/face.png", "staging/public-images/member/7/face.png"
EVERY_FILE = {("files", STAGED), ("pictures", KEY)}


@pytest.fixture
def claim(monkeypatch, settings):
    """The real `_claim_upload` over one expired receipt of space 7, without a database."""
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "files", "pictures"
    settings.AWS_S3_ENDPOINT_URL = "http://store"
    now = timezone.now()

    def run(*, converted=True, space=None):
        row = StorageQuotaReservation(
            pk=1, makerspace_id=7, object_key=KEY, final_key=KEY, staging_key=STAGED, bucket="files",
            final_bucket="pictures", storage_endpoint="http://store", size_bytes=1, converted=converted,
            expires_at=now - timedelta(days=1))
        found = SimpleNamespace(get=lambda **_kw: row)
        nobody = SimpleNamespace(filter=lambda **_kw: SimpleNamespace(first=lambda: None))
        monkeypatch.setattr(StorageQuotaReservation, "save", lambda self, **_kw: None)
        monkeypatch.setattr(StorageQuotaReservation, "objects", SimpleNamespace(
            get=found.get, select_for_update=lambda: found,
            extra=lambda **_kw: SimpleNamespace(get=lambda **_kw: SimpleNamespace(claim_version="1"))))
        monkeypatch.setattr(EvidencePhoto, "objects", SimpleNamespace(select_for_update=lambda **_kw: nobody))
        monkeypatch.setattr(storage_reservation_uploads, "lock_makerspace_rows",
                            lambda *_args, **_kw: SimpleNamespace(first=lambda: space))
        return storage_reservation_uploads._claim_upload.__wrapped__(1, now=now, cancel=False)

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
