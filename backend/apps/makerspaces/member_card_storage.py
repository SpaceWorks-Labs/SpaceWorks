"""Card photos: staging-only presigns, single promotion to an unguessable final key, private reads.

Reuses the evidence bucket helpers: the same private bucket, the same staging prefix, the
same MIME and size bounds (`EVIDENCE_ALLOWED_MIME`, `EVIDENCE_MAX_BYTES`). The final key is
never client-writable: the browser only ever receives a presign for `staging/<key>`, and
`finalize_photo` copies it into place, deletes the staging object and saves the row.
"""
from django.utils.translation import gettext
import uuid
from contextlib import contextmanager

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace
from apps.evidence import storage
from apps.makerspaces.limits_usage import add_storage, free_storage
from apps.makerspaces import member_card_photo_review as photo_review
from apps.makerspaces.limits import charge_upload, check_upload_headroom, check_upload_size
from apps.makerspaces.purge_object_receipts import record_released_files
from apps.tenant_migration.gate_runtime import boundary_tenant_write

# Decision 2099: the consent text version the web shows (`photoConsentVersion.ts`); an unknown version is refused,
# an absent one (mobile, older clients) records this one. The earlier label `2026-09` names the same wording.
PHOTO_CONSENT_VERSION = "2026-12"
PHOTO_CONSENT_VERSIONS = frozenset({PHOTO_CONSENT_VERSION})


def check_consent_version(version):
    # A non-string (a list, an object) is refused like an unknown label, never hashed (line-web-03-r4 F2).
    if not isinstance(version, str) or version not in PHOTO_CONSENT_VERSIONS:
        raise ValidationError({"consent_version": gettext("This consent text is out of date. Reload and agree again.")})


def _final_key(makerspace_id):
    return f"member-cards/{makerspace_id}/{uuid.uuid4().hex}"


def presign_photo(card, content_type, size=None):
    from apps.maker_formats import normalise_declared_mime
    content_type = normalise_declared_mime(content_type)
    if content_type not in settings.EVIDENCE_ALLOWED_MIME:
        raise ValidationError({"content_type": gettext("Unsupported image type.")})
    check_upload_headroom(card.makerspace)
    final_key = _final_key(card.makerspace_id)
    upload = storage.presigned_upload(final_key, content_type, max_bytes=photo_max_bytes(), **({"exact_bytes": size} if size is not None else {}))
    return {"object_key": final_key, "content_type": content_type, **upload}


def _validate_key(card, object_key):
    prefix = f"member-cards/{card.makerspace_id}/"
    if not object_key.startswith(prefix) or not object_key[len(prefix):] or "/" in object_key[len(prefix):]:
        # The prefix test stops one makerspace attaching another's object.
        raise ValidationError({"object_key": gettext("Unknown upload.")})


@contextmanager
def photo_upload(card, *, object_key, consent, consent_version=PHOTO_CONSENT_VERSION):
    """All the storage work of an upload, with no row lock: yields the re-encoded photo, already at its final key.
    The per-key fence stays held until the caller has committed, so a second finalize never overwrites an accepted
    photo; a photo that no row takes is deleted by the released-file sweep."""
    from apps.card_designs.stored_photo import claim_space_key
    from apps.makerspaces.storage_reservations import object_operation
    _validate_key(card, object_key)
    if not consent:
        raise ValidationError({"consent": gettext("A photo needs the member's consent to be stored.")})
    check_consent_version(consent_version)
    with object_operation(object_key), boundary_tenant_write(card.makerspace_id):
        if not card.is_active:
            raise NotFound()
        _require_unused(card, object_key)
        staging = storage.staging_key(object_key)
        size = storage.object_size(staging)
        if not size:
            raise ValidationError({"object_key": gettext("Upload not found; upload the photo first.")})
        check_upload_size(card.makerspace, size)
        if size > photo_max_bytes():
            storage.delete_object(staging)
            raise ValidationError({"object_key": gettext("Photo exceeds the size limit.")})
        storage.validate_evidence_object(staging)
        # Decision 345(a): re-encode like every other card photo. The camera's orientation is applied, then EXIF
        # (GPS, device serials, timestamps) and every other metadata block are dropped; the long edge is capped at
        # 1200 px and the stored type is what the server wrote, never the client's claim.
        from apps.card_designs.images import normalise
        data = _read_upload(staging)
        if not data:
            raise ValidationError({"object_key": gettext("Upload not found; upload the photo first.")})
        png = normalise(data, max_edge=1200, keep_alpha=False)[0]
        claim_space_key(card.makerspace_id, object_key)
        _write_photo(object_key, png)
        yield png


def _require_unused(card, object_key):
    if type(card).objects.filter(makerspace_id=card.makerspace_id, photo_object_key=object_key).exists():
        raise ValidationError({"object_key": gettext("Upload not found; upload the photo first.")})


def finalize_photo(actor, card, *, object_key, content_type, consent, source="upload",
                   consent_version=PHOTO_CONSENT_VERSION, consent_locale="", prepared=None):
    """Attach an upload. A caller that holds row locks passes `prepared` from `photo_upload`, opened before them."""
    wanted = (object_key, source, consent_version, consent_locale)
    if prepared is None:
        with photo_upload(card, object_key=object_key, consent=consent, consent_version=consent_version) as png:
            return _finish_upload(actor, card, png, *wanted)
    return _finish_upload(actor, card, prepared, *wanted)


def _finish_upload(actor, card, png, object_key, source, consent_version, consent_locale):
    """The row part of an upload; a caller's locks may be held, so no storage call runs before the commit."""
    with transaction.atomic():
        card = _attach_upload(actor, card, object_key, png, source, consent_version, consent_locale)
    # Only once the row is committed (at once outside a caller's transaction): a failed commit keeps it for a retry.
    staging = storage.staging_key(object_key)
    transaction.on_commit(lambda: storage.delete_object(staging), robust=True)
    return card


def _attach_upload(actor, card, object_key, png, source, consent_version, consent_locale):
    from apps.card_designs.stored_photo import keep_photo
    lock_makerspace(card.makerspace_id, role="write", no_key=True)
    card = type(card).objects.select_for_update().get(pk=card.pk)
    if not card.is_active:
        raise NotFound()
    _require_unused(card, object_key)
    old_key, old_size = card.photo_object_key, card.photo_size_bytes or 0
    charge_upload(card.makerspace, len(png), object_key=object_key)
    keep_photo(object_key)
    transaction.on_commit(lambda: _purge_stale_cutout(card), robust=True)
    card.photo_object_key = object_key
    card.photo_content_type = "image/png"
    card.photo_size_bytes = len(png)
    card.photo_consent_at = timezone.now()
    card.photo_consent_version = consent_version
    card.photo_consent_locale = consent_locale
    # JOIN-D: a holder-supplied photo may wait for staff approval; any change after a print flags a reprint.
    review_fields = photo_review.apply_change(card, actor, had_photo=bool(old_key), source=source)
    card.save(
        update_fields=[
            "photo_object_key", "photo_content_type", "photo_size_bytes",
            "photo_consent_at", "photo_consent_version", "photo_consent_locale", *review_fields, "updated_at",
        ]
    )
    if old_key:
        record_released_files(old_key)
        _release(card.makerspace, old_key, old_size)
    from apps.card_designs.photos import resolve_requests
    resolve_requests("member_card", card)
    audit.record(actor, "member_card.photo_updated", makerspace=card.makerspace, target=card, meta={
        "card_id": card.pk, "consent_version": consent_version, "consent_locale": consent_locale})
    return card


def replace_photo_bytes(actor, card, data, *, upload_key=None, prepared=None):
    """Release 2 L3: store a server-made photo (an accepted background clean-up).

    The holder consented to the original; the clean-up keeps that consent version. The
    original object is deleted once the replacement commits (Q-I3).
    """
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(card.makerspace_id)
    from apps.card_designs.stored_photo import keep_photo, store_new_photo
    key = prepared[0] if prepared else _final_key(card.makerspace_id)
    if upload_key:
        check_upload_size(card.makerspace, len(data))
        from .storage_reservations import record_final_key
        key = record_final_key(upload_key, key) or key
        if not prepared:  # a prepared batch photo had its source consumed before the locks
            from apps.card_designs.photo_batch import consume_file
            consume_file(upload_key)
    if prepared:
        png = prepared[1]
    else:
        with boundary_tenant_write(card.makerspace_id):
            png = store_new_photo(data, key, card.makerspace_id)[1]
    with transaction.atomic():
        lock_makerspace(card.makerspace_id, role="write", no_key=True)
        card = type(card).objects.select_for_update().get(pk=card.pk)
        if not card.is_active:
            raise NotFound()
        old_key, old_size = card.photo_object_key, card.photo_size_bytes or 0
        if upload_key:
            charge_upload(card.makerspace, len(png), object_key=upload_key, final_key=key)
        else:
            add_storage(card.makerspace, len(png))
        keep_photo(key)
        transaction.on_commit(lambda: _purge_stale_cutout(card), robust=True)
        card.photo_object_key, card.photo_content_type, card.photo_size_bytes = key, "image/png", len(png)
        card.photo_consent_at = card.photo_consent_at or timezone.now()
        card.photo_consent_version = card.photo_consent_version or PHOTO_CONSENT_VERSION
        # The holder already agreed to this photo; the clean-up changes the printed face, not the review state.
        review_fields = photo_review.apply_change(card, actor, had_photo=True, source="cleanup", review=False)
        card.save(update_fields=["photo_object_key", "photo_content_type", "photo_size_bytes",
                                 "photo_consent_at", "photo_consent_version", *review_fields, "updated_at"])
        if old_key:
            record_released_files(old_key)
            _release(card.makerspace, old_key, old_size)
        audit.record(actor, "member_card.photo_updated", makerspace=card.makerspace, target=card, meta={"card_id": card.pk})
        return card


def photo_max_bytes():
    """Decision 345: the presign, the size check and the re-encoder agree (8 MB, never above the evidence ceiling),
    so a too-large photo is refused before it is uploaded, not after."""
    from apps.card_designs.images import MAX_UPLOAD_BYTES
    return min(MAX_UPLOAD_BYTES, settings.EVIDENCE_MAX_BYTES)


def _read_upload(staging_key):
    """The staged upload's bytes (bounded by the evidence size limit), or None."""
    from apps.card_designs.storage import get_bytes
    return get_bytes(staging_key, photo_max_bytes() + 1)


def _write_photo(object_key, data):
    from apps.card_designs.storage import put_bytes
    put_bytes(object_key, data, "image/png")


def _purge_stale_cutout(card):
    """A replaced photo makes its cut-out stale (it never prints again); drop it and its storage charge."""
    from apps.card_designs.cutout_staleness import purge_if_stale
    purge_if_stale("member_card", card)


def _release(makerspace, object_key, size):
    """The row has dropped its reference: give the quota back in this transaction, delete after the commit.
    The released-file receipt the caller wrote makes the sweep finish a failed or interrupted delete."""
    if size:
        free_storage(makerspace, size)
    transaction.on_commit(lambda: storage.delete_object(object_key), robust=True)


@transaction.atomic
def delete_photo(card):
    """Delete the bytes and free the quota; the caller blanks the row."""
    if card.photo_object_key:
        lock_makerspace(card.makerspace_id, role="write", no_key=True)
        from apps.card_designs.cutouts import purge_for_card
        purge_for_card("member_card", card)  # D314c: the derived cut-out goes with its original
        # The receipt commits with the blanked row; bytes go after it, and the hourly sweep retries a failed delete.
        record_released_files(card.photo_object_key)
        space, key, size = card.makerspace, card.photo_object_key, card.photo_size_bytes or 0
        _release(space, key, size)


def photo_url(card, *, allow_pending=False):
    if not card.photo_object_key or (not allow_pending and photo_review.withheld(card)):
        return None
    try:
        return storage.presigned_get_url(card.photo_object_key)
    except Exception:
        return None


def photo_bytes(card):
    """Server-side read for PDF rendering; never exposed as a URL.

    A photo still waiting for staff approval (`cards.photo_approval`) is withheld: it prints nowhere."""
    if not card.photo_object_key or photo_review.withheld(card):
        return None
    return _read_photo(card.photo_object_key)


def _read_photo(object_key):
    try:
        response = storage._client().get_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=object_key)
        return response["Body"].read(settings.EVIDENCE_MAX_BYTES)
    except Exception:
        return None
