"""Account profile photo bytes: staging-only presign, one promotion to an unguessable key, private reads.

Same shape as `makerspaces.member_card_storage` (the card photo): the browser only ever receives a presign for
`staging/<key>`, and `finalize` re-encodes the staged upload (camera orientation applied, EXIF/GPS and every other
metadata block dropped, long edge capped), writes the normalised PNG to the final key and deletes the staging object.
The stored content type is what the SERVER wrote, never the client's claim. Keys live in the account namespace
(`account/<user_id>/profile/<uuid>`), which the storage reservations exempt from every tenant budget.
"""
import uuid

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.accounts.models_profile_photo import AccountProfilePhoto
from apps.audit import services as audit
from apps.evidence import storage
from apps.maker_formats import normalise_declared_mime
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.makerspaces.purge_object_receipts import DONE, record_released_files, was_released

# Decision 2099: the consent text version the web shows (`photoConsentVersion.ts`). A new text is a new version, added
# here before any client sends it; an unknown version is refused, never stored. The earlier label `2026-11` names
# the same wording.
PROFILE_PHOTO_CONSENT_VERSION = "2026-12"
PROFILE_PHOTO_CONSENT_VERSIONS = frozenset({PROFILE_PHOTO_CONSENT_VERSION})
MAX_EDGE = 1024


def key_prefix(user):
    return f"account/{user.pk}/profile/"


def max_bytes():
    from apps.card_designs.images import MAX_UPLOAD_BYTES
    return min(MAX_UPLOAD_BYTES, settings.EVIDENCE_MAX_BYTES)


def presign(user, content_type, size=None):
    content_type = normalise_declared_mime(content_type)
    if content_type not in settings.EVIDENCE_ALLOWED_MIME:
        raise ValidationError({"content_type": [gettext("Unsupported image type.")]})
    final_key = f"{key_prefix(user)}{uuid.uuid4().hex}"
    extra = {"exact_bytes": size} if size is not None else {}
    upload = storage.presigned_upload(final_key, content_type, max_bytes=max_bytes(), **extra)
    return {"object_key": final_key, "content_type": content_type, **upload}


def _validate_key(user, object_key):
    prefix = key_prefix(user)
    # The prefix test stops one person attaching another person's (or a space's) object.
    if not object_key.startswith(prefix) or "/" in object_key[len(prefix):]:
        raise ValidationError({"object_key": [gettext("Unknown upload.")]})


def _clean_crop(crop):
    """The four crop fractions, or None. A malformed box is a 400, never a silent drop."""
    if not crop:
        return None
    keys = ("x", "y", "width", "height")
    try:
        values = {key: float(crop[key]) for key in keys}
    except (KeyError, TypeError, ValueError):
        raise ValidationError({"crop": [gettext("Send the crop as x, y, width and height.")]}) from None
    if not all(0 <= values[key] <= 1 for key in keys) or values["width"] <= 0 or values["height"] <= 0:
        raise ValidationError({"crop": [gettext("The crop must sit inside the picture.")]})
    return values


def finalize(user, *, object_key, consent, crop=None, consent_version=PROFILE_PHOTO_CONSENT_VERSION, consent_locale=""):
    _validate_key(user, object_key)
    if not consent:
        raise ValidationError({"consent": [gettext("A photo needs your consent to be stored.")]})
    if consent_version not in PROFILE_PHOTO_CONSENT_VERSIONS:
        raise ValidationError({"consent_version": [gettext("This consent text is out of date. Reload and agree again.")]})
    box = _clean_crop(crop)
    from apps.accounts.account_obligations import lock_obligation_owner
    from apps.card_designs.images import normalise
    from apps.makerspaces.storage_reservations import object_operation

    # No row lock is held while storage works; the per-key fence serialises a double submit.
    with object_operation(object_key):
        existing = AccountProfilePhoto.objects.filter(user=user).first()
        if existing is not None and existing.object_key == object_key:
            with transaction.atomic():
                lock_obligation_owner(user)  # a closing account is refused on a repeat as on a first save
            return existing
        _require_usable(object_key)
        staging = storage.staging_key(object_key)
        size = storage.object_size(staging)
        if not size:
            raise ValidationError({"object_key": [gettext("Upload not found; upload the photo first.")]})
        if size > max_bytes():
            storage.delete_object(staging)
            raise ValidationError({"object_key": [gettext("Photo exceeds the size limit.")]})
        storage.validate_evidence_object(staging)
        data = _read(staging)
        if not data:
            raise ValidationError({"object_key": [gettext("Upload not found; upload the photo first.")]})
        png, width, height, _mean = normalise(data, max_edge=MAX_EDGE, keep_alpha=False)
        # Claim before the write: if no row follows (crash, refusal), the released-file sweep deletes the key.
        with transaction.atomic():
            record_released_files(object_key)
        _write(object_key, png)
        with transaction.atomic():
            user = lock_obligation_owner(user)
            return _attach(user, object_key, staging, png, width, height, box, consent_version, consent_locale)


def _require_usable(object_key):
    if was_released(object_key):  # a second use of an old upload link, while the sweep may still delete that key
        raise ValidationError({"object_key": [gettext("Upload not found; upload the photo first.")]})


def _attach(user, object_key, staging, png, width, height, box, consent_version, consent_locale):
    existing = AccountProfilePhoto.objects.select_for_update().filter(user=user).first()
    # The claim has done its job once a row names the key; kept, so the key is never taken again.
    TenantPurgeObjectReceipt.objects.filter(
        bucket=settings.AWS_STORAGE_BUCKET_NAME, object_key=object_key).update(next_reconcile_at=DONE)
    transaction.on_commit(lambda: storage.delete_object(staging), robust=True)
    now = timezone.now()
    old_key = existing.object_key if existing else ""
    fields = {
        "object_key": object_key, "content_type": "image/png", "size_bytes": len(png),
        "width_px": width, "height_px": height, "consent_at": now, "consent_version": consent_version,
        "consent_locale": consent_locale,
        "crop_x": box["x"] if box else None, "crop_y": box["y"] if box else None,
        "crop_width": box["width"] if box else None, "crop_height": box["height"] if box else None,
    }
    if existing is None:
        photo = AccountProfilePhoto.objects.create(user=user, **fields)
    else:
        for name, value in fields.items():
            setattr(existing, name, value)
        existing.save()
        photo = existing
    if old_key:
        record_released_files(old_key)
        transaction.on_commit(lambda: _delete_detached_photo(user.pk, old_key), robust=True)
    audit.record(user, "account.profile_photo_updated", target=user, meta={
        "replaced": bool(old_key), "consent_version": consent_version, "consent_locale": consent_locale})
    return photo


@transaction.atomic
def remove(user, *, audit_removal=True):
    photo = AccountProfilePhoto.objects.select_for_update().filter(user=user).first()
    if photo is None:
        return False
    key = photo.object_key
    photo.delete()
    record_released_files(key)
    transaction.on_commit(lambda: _delete_detached_photo(user.pk, key), robust=True)
    if audit_removal:
        audit.record(user, "account.profile_photo_removed", target=user, meta={})
    return True


@transaction.atomic
def _delete_detached_photo(user_id, key):
    from apps.accounts.models import User

    User.objects.select_for_update(no_key=True).filter(pk=user_id).exists()
    if not AccountProfilePhoto.objects.filter(user_id=user_id, object_key=key).exists():
        storage.delete_object(key)


def photo_for(user):
    return AccountProfilePhoto.objects.filter(user=user).first()


def photo_url(photo):
    if photo is None:
        return None
    try:
        return storage.presigned_get_url(photo.object_key)
    except Exception:  # noqa: BLE001 -- a storage outage hides the picture, never breaks the page
        return None


def photo_bytes(photo):
    """Server-side read (copy to a card, prefill a join form); never exposed as a URL."""
    if photo is None:
        return None
    from apps.card_designs.storage import read_optional
    return read_optional(photo.object_key, max_bytes() + 1)


def _read(key):
    """The staged upload's bytes (bounded), or None. A seam so tests replace storage I/O only."""
    from apps.card_designs.storage import get_bytes
    return get_bytes(key, max_bytes() + 1)


def _write(key, data):
    from apps.card_designs.storage import put_bytes
    put_bytes(key, data, "image/png")
