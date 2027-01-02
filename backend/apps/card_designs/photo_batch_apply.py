"""Apply a reviewed photo batch, a few photos per Celery chunk (D314c addendum).

Each photo goes through the SAME path as a single staff upload: member and staff cards through
`member_card_storage.replace_photo_bytes` (re-encode, metadata stripped, storage charged, old object freed, the
photo-needs-update request resolved), event cards through `photos.attach_bytes` (which also records the consent).
The consent is the batch's `holders_consented` confirmation. The creator's authority is re-checked at every chunk,
so a revoked staff member's batch stops. "Remove backgrounds after upload" then queues one eraser job per photo.
"""
import logging

from django.db import OperationalError, connection, transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.audit import services as audit
from apps.core.db import sqlstate
from apps.core.lock_order import lock_makerspace_rows

from . import cutouts, photo_batch_holders as roster
from .models_cutout import CardPhotoBatch, CardPhotoBatchItem
from .photo_batch import ATTACH, discard_file
from .photo_batch_files import forget_file
from .photo_batch_prepare import prepare_chunk

logger = logging.getLogger(__name__)
CHUNK = 10


def _member_card_for(kind, card):
    if kind != "staff_card":
        return card
    if card.membership_id is None:
        return None
    from apps.makerspaces.models import MemberCard
    # A staff card references the staff track; MemberCard references the same
    # person's community track. Membership ids can never be equal after U-A1.
    return MemberCard.objects.filter(membership__user_id=card.membership.user_id, makerspace_id=card.makerspace_id,
                                     revoked_at__isnull=True).first()


def _attach(actor, kind, card, data, upload_key, prepared=None):
    """-> the card kind and row that now hold the photo."""
    from . import photos
    stored = {} if prepared is None else {"prepared": prepared}
    if kind == "event_card":
        attached = photos.attach_bytes(actor, "event_card", card, data, consent=True, upload_key=upload_key, **stored)
        return kind, attached
    from apps.makerspaces.member_card_storage import replace_photo_bytes
    member = _member_card_for(kind, card)
    if member is None:
        raise LookupError("no_member_card")
    member = replace_photo_bytes(actor, member, data, upload_key=upload_key, **stored)
    photos.resolve_requests("member_card", member)
    return "member_card", member


def _apply_item(batch, space, event, item, stored):
    card = roster.load_card(batch.kind, space, item.holder_id, event, actor=batch.created_by)
    if card is None:
        return "holder_gone"
    if isinstance(stored, str):
        return stored
    try:
        okind, ocard = _attach(batch.created_by, batch.kind, card, stored[1], item.file_key, prepared=stored)
    except LookupError as exc:
        return str(exc)
    audit.record(batch.created_by, "card_photo_batch.item_applied", makerspace=space, target=batch,
                 meta={"batch_id": batch.pk, "item_id": item.pk, "card_id": ocard.pk, "holder_kind": okind})
    if batch.remove_backgrounds:
        try:
            cutouts.request(batch.created_by, okind, ocard)
        except APIException as exc:  # limit reached, switch off, provider gone: the photo itself is still applied
            return _eraser_code(exc)
    return ""


def _eraser_code(exc):
    """A short, stable reason for the review table (the column holds 32 characters; codes were cut mid-word)."""
    code = str(getattr(exc, "code", None) or exc.default_code)
    if "quota" in code or "cutout_jobs" in code:
        return "eraser_limit_reached"
    known = {"not_found": "eraser_off", "eraser_not_configured": "eraser_not_configured", "eraser_opted_out": "eraser_opted_out"}
    return known.get(code, ("eraser_" + code)[:32])


def _discard_after_commit(space_id, item_pk, key):
    """Delete a staged photo only once the chunk's transaction has committed. The item keeps its ``file_key`` until
    the object is really gone, so a rollback (or a failed delete) leaves the photo reachable for the retry instead
    of marking the item ``photo_missing``."""
    def run():
        try:
            if discard_file(key):
                forget_file(space_id, item_pk, key)
        except Exception:
            logger.exception("photo_batch_discard_failed", extra={"item_id": item_pk})
    transaction.on_commit(run)


def _drop_objects(batch, scheduled=frozenset()):
    """Schedule the delete of every staged object still held, except those this chunk already scheduled."""
    for item_pk, key in batch.items.exclude(file_key="").exclude(pk__in=scheduled).values_list("pk", "file_key"):
        _discard_after_commit(batch.makerspace_id, item_pk, key)


def _finish(batch, scheduled=frozenset()):
    items = batch.items.all()
    batch.applied_count = items.filter(state="applied").count()
    batch.failed_count = items.filter(state="failed").count()
    batch.skipped_count = items.filter(state="skipped").count()
    batch.state, batch.applied_at = CardPhotoBatch.State.DONE, timezone.now()
    batch.save()
    _drop_objects(batch, scheduled)
    audit.record(batch.created_by, "card_photo_batch.finished", makerspace=batch.makerspace, target=batch,
                 meta={"batch_id": batch.pk, "holder_kind": batch.kind, "applied": batch.applied_count,
                       "skipped": batch.skipped_count, "failed": batch.failed_count})


CHUNK_IDLE_TIMEOUT = "120s"


def _lock_storage_owner(space_id, *, archived_cleanup=()):
    try:
        with transaction.atomic():
            return lock_makerspace_rows((space_id,), role="write", no_key=True, nowait=True,
                                        archived_cleanup=archived_cleanup).only("pk").first()
    except OperationalError as exc:
        if sqlstate(exc) != "55P03":
            raise
        return None


def apply_chunk(batch_id):
    """-> True when more photos are waiting (the task re-queues itself).

    One chunk at a time per batch: the batch row is claimed FOR UPDATE with ``skip_locked`` (the same single-flight
    claim ``expire_stalled`` takes), so a worker chunk and a stalled-batch sweep can never apply the same photo twice;
    whoever loses the claim returns False and the winner re-queues itself. Inside the sweep's own transaction the
    claim is re-entrant.

    The photos are stored first, with no lock (`prepare_chunk`); the locked part only writes rows."""
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    space_id = CardPhotoBatch.objects.filter(pk=batch_id).values_list("makerspace_id", flat=True).first()
    if space_id is None:
        return False
    prepared = prepare_chunk(batch_id, space_id, CHUNK)
    with transaction.atomic():
        if _lock_storage_owner(space_id) is None:
            return False
        # A hung call must not pin the batch row lock (the sweeper resumes the batch).
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('idle_in_transaction_session_timeout', %s, true)", [CHUNK_IDLE_TIMEOUT])
        batch = CardPhotoBatch.objects.select_for_update(skip_locked=True, of=("self",)).select_related(
            "makerspace", "created_by").filter(pk=batch_id, makerspace_id=space_id, state=CardPhotoBatch.State.APPLYING).first()
        if batch is None:
            return False
        assert_write_allowed(space_id)
        return _apply_locked(batch, prepared)


def _apply_locked(batch, prepared):
    """The chunk body; ``batch`` is the row apply_chunk holds FOR UPDATE."""
    try:
        space, event = roster.authorise(batch.created_by, batch.kind, batch.makerspace_id, batch.event_id)
    except (APIException, Http404):  # authority lost since the batch was applied: nothing more is attached
        batch.items.filter(state="pending").update(state="skipped", error_code="not_authorised")
        _finish(batch)
        return False
    pending = list(batch.items.filter(state="pending").order_by("position")[:CHUNK])
    scheduled = set()
    for item in pending:
        if item.decision not in ATTACH or not item.holder_id:
            item.state = CardPhotoBatchItem.State.SKIPPED
            item.save(update_fields=["state"])
            continue
        if item.pk not in prepared:  # not stored yet (the list moved): the next chunk takes it
            continue
        try:
            with transaction.atomic():  # a savepoint: a failed photo rolls back its own rows, not the chunk
                problem = _apply_item(batch, space, event, item, prepared[item.pk])
        except Exception:
            logger.exception("photo_batch_item_failed")
            problem = "apply_failed"
        applied = not problem or problem.startswith("eraser_")
        item.state = CardPhotoBatchItem.State.APPLIED if applied else CardPhotoBatchItem.State.FAILED
        item.error_code = problem
        item.save(update_fields=["state", "error_code"])
        if item.file_key and applied:
            _discard_after_commit(batch.makerspace_id, item.pk, item.file_key)
            scheduled.add(item.pk)
    more = batch.items.filter(state="pending").exists()
    if not more:
        _finish(batch, scheduled)
    return more


RESUME_CHUNKS = 20  # at most 200 photos per sweep per batch; a longer batch simply continues on the next sweep


def _resume(batch_id):
    """-> True when the batch was resumed without error (it may still have photos waiting for the next sweep)."""
    from apps.space_controls.write_policy import enforcing_read_only, without_permits
    try:
        # Attaching photos creates records, so a read-only space refuses it here (a failed resume, then closed).
        # The sweep's permit is for deleting only.
        with without_permits(), enforcing_read_only():  # each chunk is its own transaction, so a failed one rolls back alone
            for _ in range(RESUME_CHUNKS):
                if not apply_chunk(batch_id):
                    break
    except Exception:
        logger.exception("photo_batch_resume_failed", extra={"batch_id": batch_id})
        return False
    return True


def expire_stalled(limit=20):
    """A batch still applying at its expiry lost its worker (broker loss, crash). It is RESUMED first, under a row
    lock (``skip_locked``: a worker or another sweep already on it wins, so the chunk path stays single-flight);
    only a resume that fails closes it, so its temporary photos are deleted like every other batch's
    (`purge_expired_batches` skips applying batches): the remaining photos are skipped as `expired`. A batch of an
    archived or paused space is closed the same way and never resumed. One tenant boundary per space (decision 337c)."""
    from apps.makerspaces.servability import is_servable
    from apps.operations.cloud_jobs import rotation
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    counts, closed = {"skipped": 0}, 0
    stalled = CardPhotoBatch.objects.filter(state=CardPhotoBatch.State.APPLYING, expires_at__lte=timezone.now())
    # In turn: a batch of a closed space stays stalled and must not hold back the others.
    taken = stalled.filter(pk__in=rotation.take(stalled, "card-photo-batch-stalled", limit))
    for batch_id, space_id in list(taken.order_by("pk").values_list("pk", "makerspace_id")):
        with (keep_going("card_photo_batch_expiry", batch_id=batch_id),
              fanout_tenant_write(space_id, operation="card_photo_batch_expiry", counts=counts) as ok):
            if not ok:
                continue
            batch = CardPhotoBatch.objects.select_related("makerspace").filter(
                pk=batch_id, state=CardPhotoBatch.State.APPLYING).first()
            # Resumed with no lock held: `apply_chunk` claims the batch itself.
            if batch is None or (is_servable(batch.makerspace) and _resume(batch_id)):
                continue
            with transaction.atomic():
                if _lock_storage_owner(space_id, archived_cleanup=(space_id,)) is None:
                    continue
                batch = CardPhotoBatch.objects.select_for_update(skip_locked=True, of=("self",)).select_related(
                    "makerspace", "created_by").filter(pk=batch_id, makerspace_id=space_id, state=CardPhotoBatch.State.APPLYING).first()
                if batch is None:  # locked by another worker, or it finished meanwhile
                    continue
                batch.refresh_from_db()
                batch.items.filter(state="pending").update(state="skipped", error_code="expired")
                _finish(batch)
                closed += 1
    return closed
