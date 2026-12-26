"""The photo a renewal asks for: its upload URL, and putting it on the member's card."""
from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError


def apply_renewal_photo(membership_id, user):
    """REVIEW-960 F7: the re-asked photo becomes the member's card photo (replacing the old one, consent was
    given with the upload). With no card yet it stays staged and `apply_join_photo` uses it at card issue. A
    storage failure is logged and leaves the staged reference for a retry; it never undoes the renewal."""
    import logging
    from apps.core.lock_order import lock_makerspace
    from apps.makerspaces import member_card_storage, membership_join_fields as join_fields
    from apps.makerspaces.membership_renewal_conditions import _admission_row
    from apps.makerspaces.models import MakerspaceMembership, MemberCard
    membership = MakerspaceMembership.objects.filter(pk=membership_id, user=user).first()
    card = MemberCard.objects.filter(membership=membership, revoked_at__isnull=True).select_related(
        "membership", "makerspace").first() if membership else None
    if card is None:
        return False
    def pending():
        row = _admission_row(membership)
        photo = join_fields.stored(row).get("photo") if row is not None else None
        return row, photo if photo and not photo.get("applied") else None

    try:
        with transaction.atomic():
            _found, peek = pending()
        if peek is None:
            return False
        version = peek.get("consent_version", member_card_storage.PHOTO_CONSENT_VERSION)
        # The storage work runs before any row lock.
        with member_card_storage.photo_upload(card, object_key=peek["object_key"], consent=True,
                                              consent_version=version) as png, transaction.atomic():
            lock_makerspace(membership.makerspace_id, role="write", no_key=True)
            row, photo = pending()
            if photo is None or photo["object_key"] != peek["object_key"]:
                return False
            member_card_storage.finalize_photo(
                user, card, object_key=photo["object_key"], content_type=photo["content_type"], consent=True,
                consent_version=version, consent_locale=photo.get("consent_locale", ""), prepared=png)
            values = join_fields.stored(row)
            values["photo"] = {**photo, "applied": True}
            join_fields._save(row, values, actor=user)
    except Exception:  # noqa: BLE001 -- a card photo must never undo a renewal
        logging.getLogger(__name__).warning("membership_renewal_photo_failed", extra={"membership_id": membership_id},
                                            exc_info=True)
        return False
    return True


def presign_photo(space, content_type, size=None):
    """A staging-only upload URL for the renewal photo (same bucket, MIME and size bounds as card photos)."""
    from django.conf import settings
    from apps.evidence import storage
    from apps.makerspaces import member_card_storage
    from apps.maker_formats import normalise_declared_mime
    content_type = normalise_declared_mime(content_type)
    if content_type not in settings.EVIDENCE_ALLOWED_MIME:
        raise ValidationError({"content_type": gettext("Unsupported image type.")})
    from apps.makerspaces.limits import check_upload_headroom
    check_upload_headroom(space)
    final_key = member_card_storage._final_key(space.pk)
    return {"object_key": final_key, "content_type": content_type,
            **storage.presigned_upload(final_key, content_type, max_bytes=member_card_storage.photo_max_bytes(),
                                       **({"exact_bytes": size} if size is not None else {}))}
