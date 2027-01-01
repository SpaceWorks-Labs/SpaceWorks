"""Bulk photo upload, matched to holders by file name (D314c addendum): create, add files, review, choose, apply.

Flow: staff create a batch (and confirm the holders agreed), add photos (files or a zip) in one or more requests,
review the table (matched / ambiguous / unmatched / holder already has a photo), choose, then apply. Applying goes
through the normal card-photo path (`photo_batch_apply`), one bounded Celery chunk at a time. Every file is a
private object under `card-photo-batches/` until applied or expired (7 days); the batch itself is audited once at
creation, once at apply and once at the end, and each applied photo has its own row.
"""
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.lock_order import lock_makerspace_rows, lock_makerspaces
from apps.accounts.pii_presentation import require_pii_access
from apps.audit import services as audit

from . import photo_batch_holders as roster
from .image_adapter import provider
from .images import normalise
from .models_cutout import CardPhotoBatch, CardPhotoBatchItem
from . import photo_batch_intake
from .photo_batch_intake import display_name, plan_uploads
from .photo_batch_files import consume_file, discard_file, forget_file, hold_space  # noqa: F401  (re-exported)
from .photo_names import HolderIndex, match_holder, match_status
from .storage import put_bytes, signed_url
from .switches import cutout_on

LIFETIME = timedelta(days=7)
MAX_OPEN_BATCHES = 5
ATTACH = (CardPhotoBatchItem.Decision.APPLY, CardPhotoBatchItem.Decision.REPLACE)


def eraser_available(space, kind):
    return cutout_on(space, kind) and provider.configured(space)


def get_batch(actor, space_id, batch_id):
    """The batch, after the actor's authority for ITS kind is re-checked (404 across tenants)."""
    batch = CardPhotoBatch.objects.filter(pk=batch_id, makerspace_id=space_id).first()
    if batch is None:
        raise NotFound()
    space, event = roster.authorise_batch(actor, batch)
    require_pii_access(actor, space.pk)
    return batch, space, event


@transaction.atomic
def create(actor, space, kind, event, *, holders_consented, remove_backgrounds):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(space.pk)
    require_pii_access(actor, space.pk)
    if not holders_consented:
        raise ValidationError({"holders_consented": gettext("Confirm the people in these photos agreed to them being stored and printed.")})
    if remove_backgrounds and not eraser_available(space, kind):
        raise ValidationError({"remove_backgrounds": gettext("Background removal is not set up for this space.")})
    lock_makerspace_rows((space.pk,), role="write").only('pk').get()  # L-M2: count open batches one creator at a time
    if CardPhotoBatch.objects.filter(makerspace=space, state=CardPhotoBatch.State.DRAFT).count() >= MAX_OPEN_BATCHES:
        raise ValidationError({"detail": gettext("Finish or cancel an open photo batch first.")})
    now = timezone.now()
    batch = CardPhotoBatch.objects.create(makerspace=space, kind=kind, event_id=event.pk if event else None,
                                          created_by=actor, remove_backgrounds=remove_backgrounds,
                                          holders_consented=True, expires_at=now + LIFETIME)
    audit.record(actor, "card_photo_batch.created", makerspace=space, target=batch,
                 meta={"batch_id": batch.pk, "holder_kind": kind, "event_id": batch.event_id,
                       "holders_consented": True, "remove_backgrounds": remove_backgrounds})
    return batch


def _key(batch):
    return f"card-photo-batches/{batch.makerspace_id}/{batch.pk}/{uuid.uuid4().hex}"


def add_files(batch, space, event, uploads, *, actor=None):
    """Store, validate and match the uploaded photos. -> number of non-image files skipped.

    One photo at a time (M11): read, re-encode, store, drop the bytes, so a request holds one photo in memory,
    never the whole upload. A refusal while reading deletes what this request already stored.
    """
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(space.pk)
    if batch.state != CardPhotoBatch.State.DRAFT or batch.expires_at <= timezone.now():
        raise ValidationError({"detail": gettext("This batch is no longer open.")})
    intake = plan_uploads(uploads, existing=batch.file_count)
    people = roster.holders(batch, space, event, actor)
    index, by_id = HolderIndex(people), {person["id"]: person for person in people}
    rows, names, written = [], [], []
    try:
        for name, load in intake.photos:
            row = CardPhotoBatchItem(batch=batch, filename=display_name(name))
            names.append(name)
            try:
                data = load()
                from apps.makerspaces.limits import check_upload_size
                check_upload_size(space, len(data))
                png = normalise(data, max_edge=1200, keep_alpha=False)[0]
            except ValidationError as refused:
                if "files" in getattr(refused, "detail", {}) or "code" in getattr(refused, "detail", {}):  # an intake guard, not an unreadable photo
                    raise
                row.state, row.error_code, row.decision = "failed", "unreadable_image", "skip"
                rows.append(row)
                continue
            row.file_key, row.size_bytes = _key(batch), len(png)
            from django.conf import settings
            from apps.makerspaces.storage_reservations import reserve, record_final_key
            reserve(space.pk, row.file_key, len(png), bucket=settings.AWS_STORAGE_BUCKET_NAME,
                    staging_key=row.file_key, ttl=max(1, int((batch.expires_at - timezone.now()).total_seconds())))
            written.append(row.file_key)  # also compensate an ambiguous failed PUT
            # Claim the eventual destination at intake, before a resumed worker's
            # attachment savepoint can roll it back after writing remote bytes.
            prefix = "card-photos" if batch.kind == "event_card" else "member-cards"
            record_final_key(row.file_key, f"{prefix}/{space.pk}/{row.file_key.rsplit('/', 1)[-1]}")
            put_bytes(row.file_key, png, "image/png")
            del png
            rows.append(row)
        with transaction.atomic():
            lock_makerspaces((space.pk,), role="write")
            locked = CardPhotoBatch.objects.select_for_update().get(pk=batch.pk)
            if locked.state != CardPhotoBatch.State.DRAFT or locked.expires_at <= timezone.now():
                raise ValidationError({"detail": gettext("This batch is no longer open.")})
            cap, count = photo_batch_intake.MAX_FILES, locked.items.count()
            if count + len(rows) > cap:
                raise ValidationError({"files": gettext("A batch holds at most %(n)d photos.") % {"n": cap}})
            position = locked.items.order_by("-position").values_list("position", flat=True).first() or 0
            taken = set(locked.items.exclude(holder_id=None).values_list("holder_id", flat=True))
            for position, (row, name) in enumerate(zip(rows, names, strict=True), start=position + 1):
                row.position = position
                if row.file_key:
                    match_holder(row, index, by_id, taken, name)
            CardPhotoBatchItem.objects.bulk_create(rows)
            CardPhotoBatch.objects.filter(pk=batch.pk).update(file_count=count + len(rows))
            if rows:
                audit.record(actor or batch.created_by, "card_photo_batch.files_added", makerspace=space, target=batch,
                             meta={"batch_id": batch.pk, "count": len(rows)})
    except Exception:
        for key in written:
            discard_file(key)
        raise
    finally:
        intake.close()
    batch.refresh_from_db()
    return intake.skipped


def review(batch, space, event, actor=None):
    people = roster.holders(batch, space, event, actor)
    by_id = {person["id"]: person for person in people}
    short = lambda p: {"id": p["id"], "name": p["name"], "number": p["number"]}  # noqa: E731
    items = []
    for item in roster.visible_items(batch.items.all(), batch, actor or batch.created_by, set(by_id)):
        try:
            url = signed_url(item.file_key) if item.file_key and batch.expires_at > timezone.now() else ""
        except Exception:
            url = ""
        holder = by_id.get(item.holder_id)
        items.append({"id": item.pk, "filename": item.filename, "status": match_status(item), "match_kind": item.match_kind,
                      "holder_id": item.holder_id, "holder_name": holder["name"] if holder else "",
                      "candidates": [short(by_id[c]) for c in item.candidates if c in by_id],
                      "decision": item.decision, "state": item.state, "error_code": item.error_code,
                      "thumbnail_url": url})
    return {"id": batch.pk, "kind": batch.kind, "event_id": batch.event_id, "state": batch.state,
            "remove_backgrounds": batch.remove_backgrounds, "eraser_available": eraser_available(space, batch.kind),
            "file_count": batch.file_count, "applied_count": batch.applied_count,
            "skipped_count": batch.skipped_count, "failed_count": batch.failed_count, "expires_at": batch.expires_at,
            "items": items, "holders": [short(p) for p in people]}


def choose(batch, space, event, item_id, *, holder_id=None, decision=None, set_holder=False, actor=None):
    """Pick the holder for an ambiguous or unmatched file, and/or replace / keep / skip. `set_holder` False = unchanged."""
    with transaction.atomic():
        # Re-read batch and item FOR UPDATE: the batch must still be open and the full-row item save must not
        # overwrite a concurrent choice made since the view loaded them.
        lock_makerspaces((space.pk,), role="write")
        batch = CardPhotoBatch.objects.select_for_update().get(pk=batch.pk)
        if batch.state != CardPhotoBatch.State.DRAFT or batch.expires_at <= timezone.now():
            raise ValidationError({"detail": gettext("This batch is no longer open.")})
        item = CardPhotoBatchItem.objects.select_for_update().filter(batch=batch, pk=item_id).first()
        people = roster.holders(batch, space, event, actor)
        if item is None or not roster.visible_items([item], batch, actor or batch.created_by, {p["id"] for p in people}):
            raise NotFound()
        if set_holder:
            if holder_id is None:
                item.holder_id, item.has_photo, item.decision = None, False, "skip"
            else:
                person = next((p for p in people if p["id"] == holder_id), None)
                if person is None:
                    raise ValidationError({"holder_id": gettext("That person is not part of this batch's cards.")})
                if batch.items.exclude(pk=item.pk).filter(holder_id=holder_id).exists():
                    raise ValidationError({"holder_id": gettext("Another photo is already chosen for that person.")})
                item.holder_id, item.has_photo, item.match_kind = holder_id, person["has_photo"], "manual"
                item.decision = "keep" if person["has_photo"] else "apply"
                item.error_code = "" if item.error_code == "duplicate_file" else item.error_code
        if decision:
            if decision in ("apply", "replace"):
                if not item.holder_id or item.state == "failed":
                    raise ValidationError({"decision": gettext("Choose a person first.")})
                decision = "replace" if item.has_photo else "apply"
            item.decision = decision
        item.save()
        audit.record(actor or batch.created_by, "card_photo_batch.item_chosen", makerspace=space, target=batch,
                     meta={"batch_id": batch.pk, "item_id": item.pk, "holder_id": item.holder_id,
                           "decision": item.decision})
    return item


def apply(actor, batch, space, remove_backgrounds=None):
    """Start applying: only the chosen, matched photos are attached (through the normal photo path)."""
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(space.pk)
    with transaction.atomic():
        lock_makerspaces((space.pk,), role="write")
        batch = CardPhotoBatch.objects.select_for_update().get(pk=batch.pk)
        if batch.state != CardPhotoBatch.State.DRAFT or batch.expires_at <= timezone.now():
            raise ValidationError({"detail": gettext("This batch is no longer open.")})
        count = batch.items.filter(state="pending", decision__in=ATTACH).exclude(holder_id=None).count()
        if not count:
            raise ValidationError({"detail": gettext("No photo is chosen to apply.")})
        if remove_backgrounds is not None:
            batch.remove_backgrounds = remove_backgrounds
        if batch.remove_backgrounds and not eraser_available(space, batch.kind):
            raise ValidationError({"remove_backgrounds": gettext("Background removal is not set up for this space.")})
        batch.state = CardPhotoBatch.State.APPLYING
        batch.save(update_fields=["state", "remove_backgrounds"])
        audit.record(actor, "card_photo_batch.applied", makerspace=space, target=batch,
                     meta={"batch_id": batch.pk, "holder_kind": batch.kind, "count": count})
        from .tasks import process_photo_batch
        transaction.on_commit(lambda: process_photo_batch.delay(batch.pk), robust=True)
    return batch


def cancel(actor, batch, space):
    # Conditional claim first (as purge_expired_batches does): a batch that went APPLYING after the caller read it
    # keeps its photos and is not overwritten to CANCELLED; only the winner of the claim drops the objects and audits.
    with transaction.atomic():
        lock_makerspaces((space.pk,), role="write", for_pii=True)
        claimed = CardPhotoBatch.objects.filter(pk=batch.pk, state=CardPhotoBatch.State.DRAFT).update(
            state=CardPhotoBatch.State.CANCELLED)
        if not claimed:
            raise ValidationError({"detail": gettext("This batch is no longer open.")})
        audit.record(actor, "card_photo_batch.cancelled", makerspace=space, target=batch,
                     meta={"batch_id": batch.pk, "holder_kind": batch.kind})
    batch.state = CardPhotoBatch.State.CANCELLED
    # Storage is called with no lock held; a photo that stays behind goes with `purge_expired_batches`.
    _drop_objects(batch)


def release_item_file(instance, **_kwargs):
    """post_delete on CardPhotoBatchItem: a batch removed by a space purge must not leave its photos behind."""
    if instance.file_key:
        transaction.on_commit(lambda: discard_file(instance.file_key), robust=True)


def _drop_objects(batch):
    for item in batch.items.exclude(file_key=""):
        if discard_file(item.file_key):
            forget_file(batch.makerspace_id, item.pk, item.file_key)


def purge_expired_batches(limit=50):
    """Photos of an abandoned batch are temporary: gone 7 days after creation, finished or not."""
    from django.db.models import Q

    from apps.operations.cloud_jobs import rotation
    from apps.operations.sweep_isolation import keep_going
    from apps.space_controls.write_policy import fanout_context

    now = timezone.now()
    due = CardPhotoBatch.objects.filter(expires_at__lte=now).filter(
        Q(cleanup_retry_at__isnull=True) | Q(cleanup_retry_at__lte=now))
    rows = due.exclude(state=CardPhotoBatch.State.APPLYING).filter(
        pk__in=CardPhotoBatchItem.objects.filter(file_key__gt="").values("batch_id"))
    # In turn: a batch of a space that takes no writes now stays due and must not hold back the others.
    for batch in rotation.batch(rows, "card-photo-batch-expired", limit):
        # A paused space still loses them on time; one that is being moved waits.
        with keep_going("card_photo_batches", batch_id=batch.pk), fanout_context("card_photo_batch_expiry"):
            if not _claim_expired(batch):
                continue
            _drop_objects(batch)
            if batch.items.exclude(file_key="").exists():
                with transaction.atomic():
                    hold_space(batch.makerspace_id)
                    CardPhotoBatch.objects.filter(pk=batch.pk).update(cleanup_retry_at=now + timedelta(hours=6))
    return 0


@transaction.atomic
def _claim_expired(batch):
    """The space takes writes, and the batch is closed: one that went APPLYING after the read keeps its photos."""
    hold_space(batch.makerspace_id)
    if batch.state != CardPhotoBatch.State.DRAFT:
        return True
    return bool(CardPhotoBatch.objects.filter(
        pk=batch.pk, state=CardPhotoBatch.State.DRAFT).update(state=CardPhotoBatch.State.CANCELLED))
