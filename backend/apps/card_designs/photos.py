"""Holder photos for programme and event cards, and the "photo needs update" request.

Member-card photos keep their existing flow (`makerspaces.member_card_storage`). Here:
the browser gets a presign for `staging/<final>` only; finalising reads the staged
bytes, sniffs and re-encodes them (metadata stripped, <= 1200 px), writes the final
key server-side, charges storage and records consent (Hard Rule: staging -> final).
"""
from django.utils.translation import gettext
import uuid
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.makerspaces.limits import charge_upload, check_upload_headroom, check_upload_size
from apps.makerspaces.purge_object_receipts import record_released_files
from apps.operations.sweep_isolation import keep_going
from apps.tenant_migration.gate_runtime import fanout_tenant_write

from .images import MAX_UPLOAD_BYTES, normalise
from .models import CardPhotoRequest
from .storage import delete_quietly, discard_staging_on_commit, presign_staging, put_bytes, take_staging

# Decision 2099: the consent text version the web's wallet shows (`photoConsentVersion.ts`); an unknown version is
# refused, an absent one records this one. The earlier label `2026-11` names the same wording.
CARD_PHOTO_CONSENT_VERSION = "2026-12"
CARD_PHOTO_CONSENT_VERSIONS = frozenset({CARD_PHOTO_CONSENT_VERSION})
REMINDER_AFTER = timedelta(days=7)


def final_key(card):
    return f"card-photos/{card.makerspace_id}/{uuid.uuid4().hex}"


def _holder_upload_prefix(card, actor):
    return f"v2-{card._meta.model_name}-{card.pk}-{actor.pk}-"


def _valid_key(card, key, actor):
    prefix = f"card-photos/{card.makerspace_id}/"
    if not isinstance(key, str) or not key.startswith(prefix) or "/" in key[len(prefix):]:
        raise ValidationError({"object_key": gettext("Unknown upload.")})
    suffix = key[len(prefix):]
    if suffix.startswith("v2-") and not suffix.startswith(_holder_upload_prefix(card, actor)):
        raise ValidationError({"object_key": gettext("Unknown upload.")})


def presign(card, content_type, size=None, *, actor=None):
    from .images import ALLOWED
    if content_type not in ALLOWED:
        raise ValidationError({"content_type": gettext("Upload a PNG, JPEG or WebP photo.")})
    check_upload_headroom(card.makerspace)
    key = (final_key(card) if actor is None else
           f"card-photos/{card.makerspace_id}/{_holder_upload_prefix(card, actor)}{uuid.uuid4().hex}")
    return {"object_key": key, "content_type": content_type, **presign_staging(key, content_type, MAX_UPLOAD_BYTES, **({"exact_bytes": size} if size is not None else {}))}


def _check_consent_version(version):
    if version not in CARD_PHOTO_CONSENT_VERSIONS:
        raise ValidationError({"consent_version": gettext("This consent text is out of date. Reload and agree again.")})


def attach_bytes(actor, kind, card, data, *, consent, is_upload=True, upload_key=None, object_key=None,
                 consent_version=CARD_PHOTO_CONSENT_VERSION, consent_locale="", prepared=None):
    """Store already-validated bytes as the card's photo; frees the old object. These cards keep no locale column:
    the append-only audit row is the record of the language the consent text was shown in (decision 2099)."""
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(card.makerspace_id)
    from apps.makerspaces.limits_usage import add_storage, free_storage
    from .stored_photo import keep_photo
    if not consent:
        raise ValidationError({"consent": gettext("A photo needs the holder's consent to be stored.")})
    _check_consent_version(consent_version)
    if is_upload:
        check_upload_size(card.makerspace, len(data))
    png = prepared[1] if prepared else normalise(data, max_edge=1200, keep_alpha=False)[0]
    key = prepared[0] if prepared else object_key or final_key(card)
    if upload_key:
        from apps.makerspaces.storage_reservations import record_final_key
        key = record_final_key(upload_key, key) or key
        if upload_key.startswith("card-photo-batches/") and not prepared:  # else consumed already
            from .photo_batch import consume_file
            consume_file(upload_key)
    with transaction.atomic():
        lock_makerspace(card.makerspace_id, role="write", no_key=True)
        row = type(card).objects.select_for_update().get(pk=card.pk)
        old_key, old_size = row.photo_object_key, row.photo_size_bytes or 0
        # Charge first: a space at its storage cap is refused before any bytes reach the bucket (no orphan object).
        if is_upload:
            charge_upload(row.makerspace, len(png), object_key=upload_key, final_key=key)
        else:
            add_storage(row.makerspace, len(png))
        if prepared:  # already written with no lock
            keep_photo(key)
        else:
            put_bytes(key, png, "image/png")
        transaction.on_commit(lambda: _purge_stale_cutout(kind, row), robust=True)
        row.photo_object_key, row.photo_content_type, row.photo_size_bytes = key, "image/png", len(png)
        row.photo_consent_at, row.photo_consent_version = timezone.now(), consent_version
        row.save(update_fields=["photo_object_key", "photo_content_type", "photo_size_bytes", "photo_consent_at",
                                "photo_consent_version", "updated_at"])
        resolve_requests(kind, row)
        if kind == "programme_card":
            audit.record(actor, "id_programme.card_photo_updated", makerspace=row.makerspace, target=row,
                         meta={"card_id": row.pk, "consent_version": consent_version, "consent_locale": consent_locale})
        else:
            audit.record(actor, "event_card.photo_updated", makerspace=row.makerspace, target=row,
                         meta={"card_id": row.pk, "consent_version": consent_version, "consent_locale": consent_locale})
        if old_key:
            record_released_files(old_key)
            free_storage(row.makerspace, old_size)  # with the row; the receipt covers a failed delete
            transaction.on_commit(lambda: delete_quietly(old_key), robust=True)
    return row


def _purge_stale_cutout(kind, card):
    """A replaced photo leaves its cut-out stale (never printed); delete it so its storage charge goes back too."""
    from .cutout_staleness import purge_if_stale
    purge_if_stale(kind, card)


def finalize(actor, kind, card, *, object_key, consent, staff_card_for=None,
             consent_version=CARD_PHOTO_CONSENT_VERSION, consent_locale=""):
    """Storage runs with no row lock: check, write under the per-key fence, then check again and attach."""
    from apps.makerspaces.storage_reservations import object_operation
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from .stored_photo import store_new_photo

    _valid_key(card, object_key, actor)

    def admit():
        return _admit(actor, kind, card, object_key, consent, consent_version, staff_card_for)

    with object_operation(object_key), boundary_tenant_write(card.makerspace_id):
        with transaction.atomic():
            current, done = admit()
        if done:
            return current
        data = take_staging(object_key, MAX_UPLOAD_BYTES)
        if data is None:
            raise ValidationError({"object_key": gettext("Upload not found; upload the photo first.")})
        check_upload_size(current.makerspace, len(data))
        prepared = store_new_photo(data, object_key, current.makerspace_id)
        with transaction.atomic():
            current, done = admit()
            if done:
                return current
            row = attach_bytes(actor, kind, current, data, consent=consent, upload_key=object_key,
                               object_key=object_key, consent_version=consent_version,
                               consent_locale=consent_locale, prepared=prepared)
            discard_staging_on_commit(object_key)
            if staff_card_for is not None:
                record_staff_photo(actor, kind, row)
    return row


def _admit(actor, kind, card, object_key, consent, consent_version, staff_card_for):
    """Caller's transaction: -> (the locked card, whether this upload is already on it)."""
    from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
    from .holder_access import own_card

    lock_makerspace(card.makerspace_id, role="write", no_key=True)
    if staff_card_for is None:
        _spec, card = own_card(actor, kind, card.pk, write=True)
    else:
        # Staff edits recheck organiser or programme authority against the locked card.
        get_object_or_404(type(card).objects.select_for_update(), pk=card.pk, makerspace_id=card.makerspace_id)
        card = staff_card_for(actor, card.pk)
    if not consent:
        raise ValidationError({"consent": gettext("A photo needs the holder's consent to be stored.")})
    _check_consent_version(consent_version)
    done = bool(card.photo_object_key) and (
        card.photo_object_key == object_key or StorageQuotaReservation.objects.filter(
            makerspace_id=card.makerspace_id, object_key=object_key,
            final_key=card.photo_object_key, converted=True).exists())
    return card, done


def record_staff_photo(actor, kind, card):
    with transaction.atomic():
        lock_makerspace(card.makerspace_id, role="write", no_key=True)
        audit.record(actor, "card.photo_set_by_staff", makerspace=card.makerspace, target=card,
                     meta={"holder_kind": kind, "card_id": card.pk, "holder_consented": True})


def remove(actor, kind, card):
    from apps.makerspaces.limits_usage import free_storage
    with transaction.atomic():
        lock_makerspace(card.makerspace_id, role="write", no_key=True)
        # Lock the holder row so two concurrent removes cannot both read the same key/size and
        # both give the storage back (double decrement); the loser sees the cleared key and exits.
        card = type(card).objects.select_for_update().get(pk=card.pk)
        if not card.photo_object_key:
            return card
        key, size = card.photo_object_key, card.photo_size_bytes or 0
        card.photo_object_key, card.photo_content_type, card.photo_size_bytes = "", "", None
        card.photo_consent_at, card.photo_consent_version = None, ""
        card.save(update_fields=["photo_object_key", "photo_content_type", "photo_size_bytes", "photo_consent_at",
                                 "photo_consent_version", "updated_at"])
        from .cutouts import purge_for_card
        purge_for_card(kind, card)  # D314c: the derived cut-out goes with its original
        record_released_files(key)
        # Bucket delete is an outbound call: run it after commit so the holder lock is not held across it.
        transaction.on_commit(lambda: delete_quietly(key), robust=True)
        free_storage(card.makerspace, size)
        if kind == "programme_card":
            audit.record(actor, "id_programme.card_photo_removed", makerspace=card.makerspace, target=card,
                         meta={"card_id": card.pk})
        else:
            audit.record(actor, "event_card.photo_removed", makerspace=card.makerspace, target=card,
                         meta={"card_id": card.pk})
    return card


def photo_bytes(card):
    from .storage import read_optional
    return read_optional(getattr(card, "photo_object_key", ""), MAX_UPLOAD_BYTES)


@transaction.atomic
def request_update(actor, kind, card, reason):
    """Q-I4: the card stays valid; the holder is told now and reminded once after 7 days."""
    lock_makerspace(card.makerspace_id, role="write", no_key=True)
    row = CardPhotoRequest.objects.filter(**{kind: card}, resolved_at__isnull=True).first()
    if row is None:
        row = CardPhotoRequest.objects.create(makerspace_id=card.makerspace_id, requested_by=actor,
                                              reason=(reason or "")[:300], **{kind: card})
    audit.record(actor, "card.photo_requested", makerspace=card.makerspace, target=card,
                 meta={"card_id": card.pk, "holder_kind": kind, "request_id": row.pk})
    from .notifications import photo_requested
    transaction.on_commit(lambda: photo_requested(row.pk), robust=True)
    return row


def resolve_requests(kind, card):
    CardPhotoRequest.objects.filter(**{kind: card}, resolved_at__isnull=True).update(resolved_at=timezone.now())


class ReminderNotWritten(Exception):
    """The notice of a photo reminder could not be written; the request stays due."""


def send_due_reminders(*, limit=200):
    from apps.accounts import rbac
    from apps.operations.cloud_jobs import bounded
    from .notifications import photo_requested
    from .switches import live_holder_q
    # Only card kinds switched on for their space (#183B); an off kind keeps its request.
    due = rbac.scope_for_scheduled_work(CardPhotoRequest.objects.filter(
        live_holder_q(), resolved_at__isnull=True, reminded_at__isnull=True,
        created_at__lte=timezone.now() - REMINDER_AFTER)).order_by("pk")
    sent, counts = 0, {}
    # The limit counts reminders, not rows read: requests that must wait may not hold back the others.
    for row in bounded.page(due, "card-photo-reminders"):
        if sent >= limit:
            break
        # Each row under its own space's gate: a frozen or moved space waits, and nothing is stamped there.
        with keep_going("card_designs.photo_reminder", request_id=row.pk), fanout_tenant_write(
                row.makerspace_id, operation="card_designs.photo_reminder", counts=counts) as allowed:
            if not allowed:
                continue
            # The stamp and the notice are saved together or not at all, so the one reminder is never lost.
            with transaction.atomic():
                lock_makerspace(row.makerspace_id, role="write", no_key=True)
                claimed = CardPhotoRequest.objects.filter(live_holder_q(), pk=row.pk, resolved_at__isnull=True,
                                                          reminded_at__isnull=True).update(reminded_at=timezone.now())
                if claimed:
                    result = photo_requested(row.pk, reminder=True)
                    if result is not None and result.failed_counts:
                        raise ReminderNotWritten
            sent += bool(claimed)
    return sent
