"""Mutation tests for evidence charging, upload admission, and reservation expiry."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone, translation
from rest_framework.exceptions import ValidationError

from apps.evidence.finalization import charge_storage_once
from apps.evidence.models import EvidencePhoto, EvidenceUploadFinalization
from apps.evidence.services_upload import issue_upload, upload_maximum
from apps.evidence.storage import evidence_object_key
from apps.makerspaces import limits, limits_uploads, limits_usage, storage_reservations
from apps.makerspaces.models import Makerspace
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from apps.managed_hosting import extra_quotas
from tests.return_helpers import make_space
from tests.test_request_workflow import make_member

pytestmark = pytest.mark.django_db
NO_KEY_LOCK = f'FOR NO KEY UPDATE OF "{Makerspace._meta.db_table}"'


@pytest.fixture
def evidence_space():
    return make_space("mutation-final-evidence")


@pytest.fixture
def upload_kwargs(evidence_space):
    return {
        "actor": make_member("mutation-final-evidence-staff", evidence_space),
        "evidence_type": EvidencePhoto.EvidenceType.ISSUE,
        "content_type": "image/png",
    }


@pytest.fixture
def photo(evidence_space, upload_kwargs):
    return EvidencePhoto.objects.create(
        makerspace=evidence_space,
        uploaded_by=upload_kwargs["actor"],
        evidence_type=upload_kwargs["evidence_type"],
        object_key=evidence_object_key(evidence_space.pk, upload_kwargs["evidence_type"]),
        content_type=upload_kwargs["content_type"],
    )


def _selects_on(queries, model):
    table = connection.ops.quote_name(model._meta.db_table)
    return [
        (index, query["sql"].strip())
        for index, query in enumerate(queries)
        if query["sql"].startswith("SELECT ") and f"FROM {table} " in query["sql"]
    ]


def _post_presign(_key, _content_type, **_options):
    return {"url": "u", "fields": {}}


def test_charge_storage_locks_makerspace_then_photo_then_finalization(photo):
    # The idempotent retry still takes all three locks. The first charge also
    # takes quota locks inside charge_upload, including a plain makerspace lock.
    EvidenceUploadFinalization.objects.create(
        evidence=photo,
        status=EvidenceUploadFinalization.Status.FINALIZED,
        size_bytes=77,
        content_type="image/png",
        quota_charged=True,
    )

    with CaptureQueriesContext(connection) as captured:
        charge_storage_once(photo, 77)

    queries = captured.captured_queries
    makerspace_selects = _selects_on(queries, Makerspace)
    makerspace_locks = [
        index for index, sql in makerspace_selects if sql.endswith(NO_KEY_LOCK)
    ]
    # One lock call may read the row twice: once to admit the writer, once to return it.
    assert makerspace_locks
    assert not any(" FOR UPDATE" in sql for _, sql in makerspace_selects)

    photo_locks = [
        index for index, sql in _selects_on(queries, EvidencePhoto) if sql.endswith("FOR UPDATE")
    ]
    assert len(photo_locks) == 1
    sidecar_selects = _selects_on(queries, EvidenceUploadFinalization)
    assert len(sidecar_selects) == 1
    assert makerspace_locks[-1] < photo_locks[0] < sidecar_selects[0][0]


@pytest.mark.parametrize(
    ("sidecar_type", "expected_type"),
    [("", "image/png"), ("image/webp", "image/webp")],
    ids=["fill-empty", "preserve-existing"],
)
def test_charge_storage_fills_only_missing_finalization_content_type(
    photo, sidecar_type, expected_type,
):
    state = EvidenceUploadFinalization.objects.create(
        evidence=photo,
        status=EvidenceUploadFinalization.Status.FINALIZED,
        size_bytes=77,
        content_type=sidecar_type,
        quota_charged=False,
    )
    space = photo.makerspace
    storage_before = space.storage_bytes_used

    charge_storage_once(photo, 77)

    state.refresh_from_db()
    space.refresh_from_db()
    assert state.content_type == expected_type
    assert state.quota_charged is True
    assert space.storage_bytes_used == storage_before + 77


@pytest.mark.parametrize("cap", [500, None], ids=["capped", "uncapped"])
def test_upload_maximum_checks_one_byte_only_with_a_cap(evidence_space, monkeypatch, settings, cap):
    settings.EVIDENCE_MAX_BYTES = 10_000
    calls = []

    def record_size_check(space, size_bytes):
        calls.append((space, size_bytes))

    monkeypatch.setattr(limits_uploads, "check_upload_size", record_size_check)
    monkeypatch.setattr(limits_uploads, "upload_cap", lambda space: cap)

    assert upload_maximum(evidence_space, 300) == 300
    expected_calls = [(evidence_space, 300)]
    if cap is not None:
        expected_calls.append((evidence_space, 1))
    assert calls == expected_calls


@pytest.mark.parametrize(
    ("used", "expected_maximum"), [(30, 70), (100, 1)], ids=["room-left", "exhausted"],
)
def test_upload_maximum_uses_remaining_storage_with_one_byte_floor(
    evidence_space, monkeypatch, settings, used, expected_maximum,
):
    settings.EVIDENCE_MAX_BYTES = 10_000
    monkeypatch.setattr(limits_usage, "_storage", lambda space: used)
    monkeypatch.setattr(extra_quotas, "extra_used", lambda space, key: 0)
    monkeypatch.setattr(limits, "resource_limit", lambda space, key: 100 if key == "storage" else None)

    assert upload_maximum(evidence_space, None) == expected_maximum


@pytest.mark.parametrize("size_bytes", [1, 1000])
def test_issue_upload_persists_inclusive_size_boundaries(evidence_space, upload_kwargs, settings, size_bytes):
    settings.EVIDENCE_MAX_BYTES = 1000

    photo, _ = issue_upload(
        evidence_space, size_bytes=size_bytes, presigner=_post_presign, **upload_kwargs,
    )

    assert EvidencePhoto.objects.get(pk=photo.pk).size_bytes == size_bytes


@pytest.mark.parametrize("size_bytes", [0, 1001])
def test_issue_upload_rejects_out_of_range_sizes_with_exact_error(
    evidence_space, upload_kwargs, settings, size_bytes,
):
    settings.EVIDENCE_MAX_BYTES = 1000

    with translation.override("en"), pytest.raises(ValidationError) as exc:
        issue_upload(evidence_space, size_bytes=size_bytes, presigner=_post_presign, **upload_kwargs)

    assert exc.value.status_code == 400
    assert exc.value.detail["code"] == "upload_limit"
    assert exc.value.detail["detail"] == "Upload size must be between 1 and 1000 bytes."
    assert set(exc.value.detail) == {"code", "detail"}
    assert not EvidencePhoto.objects.filter(makerspace=evidence_space).exists()


def test_issue_upload_takes_no_key_update_makerspace_lock(evidence_space, upload_kwargs):
    with CaptureQueriesContext(connection) as captured:
        issue_upload(evidence_space, size_bytes=77, presigner=_post_presign, **upload_kwargs)

    # reserve() also locks the makerspace, after issue_upload's own SELECT.
    # The admission check reads the row without a lock before that.
    locks = [sql for _, sql in _selects_on(captured.captured_queries, Makerspace) if " FOR " in sql]
    assert locks and locks[0].endswith(NO_KEY_LOCK)


@pytest.mark.parametrize(
    "transport", [{}, {"method": "PUT", "headers": {"X": "y"}}], ids=["post", "put"],
)
def test_issue_upload_covers_reservation_for_full_presign_ttl(
    evidence_space, upload_kwargs, monkeypatch, settings, transport,
):
    real_reserve = storage_reservations.reserve

    def reserve_with_expired_hold(*args, **kwargs):
        reservation = real_reserve(*args, **kwargs)
        reservation.expires_at = timezone.now() - timedelta(hours=1)
        reservation.save(update_fields=["expires_at"])
        return reservation

    def presign(_key, _content_type, **_options):
        return {"url": "u", "fields": {}, **transport}

    monkeypatch.setattr(storage_reservations, "reserve", reserve_with_expired_hold)

    photo, data = issue_upload(evidence_space, size_bytes=77, presigner=presign, **upload_kwargs)

    expires_at = StorageQuotaReservation.objects.get(object_key=photo.object_key).expires_at
    expected_expiry = timezone.now() + timedelta(seconds=settings.EVIDENCE_URL_TTL_SECONDS)
    tolerance = timedelta(seconds=5)
    assert expected_expiry - tolerance <= expires_at <= expected_expiry + tolerance
    assert set(data) == {"evidence_id", "upload_url", "fields", "object_key"} | set(transport)
    assert data["evidence_id"] == photo.pk
    assert data["object_key"] == photo.object_key
    assert data["upload_url"] == "u"
    assert data["fields"] == {}
    if transport:
        assert data["method"] == "PUT"
        assert data["headers"] == {"X": "y"}
