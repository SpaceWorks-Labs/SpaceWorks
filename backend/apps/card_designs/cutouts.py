"""Private photo cutouts (314c), tied to source_key. Off retains jobs; opted-out photos are never sent."""
import logging
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.lock_order import lock_audited_rows, lock_makerspaces
from apps.audit import services as audit
from apps.makerspaces import limits_usage
from apps.makerspaces.purge_object_receipts import record_released_files

from .holders import spec_for
from .cutout_variants import input_mime, may_send_photo, photo_variant_bytes
from .image_adapter import client, provider
from .image_adapter.errors import AdapterError
from .models_cutout import CardPhotoCutout
from .storage import delete_quietly, put_bytes, signed_url
from .switches import cutout_on

logger = logging.getLogger(__name__)
LIMIT_KEY = "photo_cutout_jobs_monthly"
MAX_ATTEMPTS = 4
BACKOFF_SECONDS = (30, 120, 600)
STALE_AFTER_SECONDS = 15 * 60


def owner(kind, card):
    """-> (kind, card) whose photo this holder shows, or None. A staff card shows its member card's photo."""
    if kind != "staff_card":
        return kind, card
    from apps.makerspaces.models import MemberCard
    if hasattr(card, "_render_member_photo"):
        return ("member_card", card._render_member_photo) if card._render_member_photo else None
    if not card.membership_id:
        return None
    member = MemberCard.objects.filter(membership__user_id=card.membership.user_id, makerspace_id=card.makerspace_id,
                                       revoked_at__isnull=True).exclude(photo_object_key="").first()
    return ("member_card", member) if member else None


def _current_key(kind, card):
    return getattr(card, "photo_object_key", "") or ""


def row_for(kind, card):
    if hasattr(card, "_render_cutout"):
        return card._render_cutout
    return CardPhotoCutout.objects.filter(**{kind: card}).first()


def _state(row, kind, card):
    if row is None:
        return "none"
    if row.source_key != _current_key(kind, card):
        return "stale"
    return row.state


def status(kind, card, *, space=None):
    """The shape the UI reads: availability, state, choice and a short-lived private image link."""
    space = space or card.makerspace
    own = owner(kind, card)
    row = row_for(*own) if own else None
    state = _state(row, *own) if own else "none"
    url = ""
    if state == "done" and row.cutout_key:
        try:
            url = signed_url(row.cutout_key)
        except Exception:
            logger.warning("cutout_link_unavailable")
    return {"available": bool(own) and cutout_on(space, kind) and provider.configured(space), "state": state,
            "error_code": row.error_code if row and state in ("failed", "queued") else "",
            "use": "cutout" if row and state == "done" and row.use_cutout else "original", "image_url": url,
            "width": row.width if row and state == "done" else 0, "height": row.height if row and state == "done" else 0,
            "requested_at": row.created_at if row else None}


def _require_on(space, kind):
    if not cutout_on(space, kind):
        raise NotFound()


def _audit(actor, action, row, kind, extra=None):
    audit.record(actor, action, makerspace=row.makerspace, target=row,
                 meta={"card_id": row.holder_id, "holder_kind": kind, "cutout_id": row.pk, **(extra or {})})


@transaction.atomic
def request(actor, kind, card, *, by_holder=False, consent=False):
    """Queue a background removal for the holder's current photo. Returns the (possibly already queued) row."""
    from apps.managed_hosting.extra_quotas import check_extra_quota
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    space = card.makerspace
    assert_write_allowed(space.pk)
    _require_on(space, kind)
    own = owner(kind, card)
    if own is None or not _current_key(*own):
        raise ValidationError({"detail": gettext("Add a photo first.")})
    if not provider.configured(space):
        raise ValidationError({"detail": gettext("No eraser service is set up for this space."),
                               "code": "eraser_not_configured"})
    if by_holder and not consent:
        raise ValidationError({"consent": gettext("Agree to your photo being sent to the eraser service first.")})
    okind, ocard = own
    from .eraser_notice import NOTICE_VERSION, refuse_if_opted_out
    lock_makerspaces((space.pk, ocard.makerspace_id), role="write", serialize=True)
    ocard = type(ocard).objects.select_for_update().filter(pk=ocard.pk).first()
    if ocard is None or not _current_key(okind, ocard):
        raise ValidationError({"detail": gettext("Add a photo first.")})
    refuse_if_opted_out(okind, ocard)  # Check the choice under the same space lock as set_opt_out.
    existing = row_for(okind, ocard)
    if existing and existing.source_key == _current_key(okind, ocard) and existing.state in ("queued", "running"):
        return existing
    check_extra_quota(space, LIMIT_KEY)
    if existing:
        purge_row(existing)
    row = CardPhotoCutout.objects.create(makerspace=ocard.makerspace, requested_by=actor, by_holder=by_holder,
                                         consent_at=timezone.now() if by_holder else None, notice_version=NOTICE_VERSION,
                                         source_key=_current_key(okind, ocard), **{okind: ocard})
    _audit(actor, "card.photo_cutout_requested", row, okind, {"by_holder": by_holder})
    from .tasks import dispatch_cutout
    transaction.on_commit(lambda: dispatch_cutout(row.pk), robust=True)
    return row


def _claim(cutout_id):
    """Take a queued (or abandoned running) row for one attempt; None when there is nothing to do."""
    with transaction.atomic():
        row = _locked_rows(cutout_id).first()
        if row is None or not cutout_on(row.makerspace, row.holder_kind):
            return None
        abandoned = row.state == "running" and row.updated_at < timezone.now() - timedelta(seconds=STALE_AFTER_SECONDS)
        if row.state != "queued" and not abandoned:
            return None
        if abandoned and row.attempts >= MAX_ATTEMPTS:  # a worker died (hard time limit) on every try: stop here
            _fail(row, "provider_timeout")
            return None
        row.state, row.attempts = CardPhotoCutout.State.RUNNING, row.attempts + 1
        row.save(update_fields=["state", "attempts", "updated_at"])
        return row


def _locked_rows(cutout_id):
    return lock_audited_rows(CardPhotoCutout.objects.filter(pk=cutout_id), role="write")


def _live(cutout_id, *, locked=False, attempt=None):
    rows = _locked_rows(cutout_id) if locked else CardPhotoCutout.objects.filter(pk=cutout_id)
    rows = rows.filter(attempts=attempt) if attempt is not None else rows
    row = rows.filter(state="running").first()
    return row if row and cutout_on(row.makerspace, row.holder_kind) else None


@transaction.atomic
def _fail(row, code, *, retryable=False):
    row = _live(row.pk, locked=True, attempt=row.attempts)
    if row is None:
        return None
    if retryable and row.attempts < MAX_ATTEMPTS:
        CardPhotoCutout.objects.filter(pk=row.pk).update(state="queued", error_code=code)
        return BACKOFF_SECONDS[min(row.attempts - 1, len(BACKOFF_SECONDS) - 1)]
    row.state, row.error_code, row.finished_at = CardPhotoCutout.State.FAILED, code, timezone.now()
    row.save(update_fields=["state", "error_code", "finished_at", "updated_at"])
    _audit(row.requested_by, "card.photo_cutout_failed", row, row.holder_kind, {"error_code": code})


def timed_out(cutout_id):
    """The attempt hit the task's soft time limit: requeue with backoff like a provider timeout, or give up."""
    row = _live(cutout_id)
    return _fail(row, "provider_timeout", retryable=True) if row else None


def run(cutout_id):
    """Run one attempt and return the retry delay in seconds, if any."""
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    pending = CardPhotoCutout.objects.filter(pk=cutout_id).first()
    if pending is None or not cutout_on(pending.makerspace, pending.holder_kind):
        return None
    row = _claim(cutout_id)
    if row is None:
        return None
    kind, space = row.holder_kind, row.makerspace
    card = getattr(row, kind)
    assert_write_allowed(space.pk)
    data = spec_for(kind).photo_bytes(card) if row.source_key == _current_key(kind, card) else None
    config = provider.resolve(space)
    mime = input_mime(data) if data else ""
    if not data or config is None or not mime:
        return _fail(row, "photo_missing" if not data else ("not_configured" if config is None else "input_not_allowed"))
    if _live(row.pk, attempt=row.attempts) is None:
        return None
    if not may_send_photo(kind, card):  # the card or account may have ended while the job waited
        return _fail(row, "card_revoked")
    try:
        png, width, height = client.remove_background(config, data, mime)
    except AdapterError as exc:
        return _fail(row, exc.code, retryable=exc.retryable)
    key = f"card-cutouts/{space.pk}/{uuid.uuid4().hex}"
    charged = False  # M10: free only what was charged (a refusal at the cap charged nothing)
    try:
        if _live(row.pk, attempt=row.attempts) is None:
            return None
        limits_usage.add_storage(space, len(png))
        charged = True
        put_bytes(key, png, "image/png")
    except Exception:
        if charged:
            limits_usage.free_storage(space, len(png))
            delete_quietly(key)
        logger.warning("cutout_store_failed")
        return _fail(row, "storage_unavailable")
    with transaction.atomic():
        fresh = _live(row.pk, locked=True, attempt=row.attempts)
        card = getattr(fresh, kind) if fresh else None
        if fresh is None or card is None or fresh.source_key != _current_key(kind, card):
            record_released_files(key)
            transaction.on_commit(lambda: (delete_quietly(key), limits_usage.free_storage(space, len(png))), robust=True)
            return None
        fresh.state, fresh.cutout_key, fresh.content_type = CardPhotoCutout.State.DONE, key, "image/png"
        fresh.size_bytes, fresh.width, fresh.height = len(png), width, height
        fresh.provider_scope, fresh.error_code, fresh.finished_at = config.scope, "", timezone.now()
        fresh.save()
        _audit(fresh.requested_by, "card.photo_cutout_done", fresh, kind, {"provider_scope": config.scope})
    return None


@transaction.atomic
def set_use(actor, kind, card, use):
    """"Use cut-out" or "Use original": which one the card's photo layer shows by default."""
    space = card.makerspace
    _require_on(space, kind)
    own = owner(kind, card)
    row = row_for(*own) if own else None
    if row is None or _state(row, *own) != "done":
        raise ValidationError({"detail": gettext("There is no cut-out ready to use.")})
    lock_makerspaces((row.makerspace_id,), role="write")
    row.use_cutout = use == "cutout"
    row.save(update_fields=["use_cutout", "updated_at"])
    _audit(actor, "card.photo_cutout_choice", row, own[0], {"use": use})
    return row


@transaction.atomic
def discard(actor, kind, card):
    """Remove the cut-out (object and row); the original photo is untouched."""
    _require_on(card.makerspace, kind)
    own = owner(kind, card)
    row = row_for(*own) if own else None
    if row is None:
        raise NotFound()
    lock_makerspaces((row.makerspace_id,), role="write")
    _audit(actor, "card.photo_cutout_discarded", row, own[0])
    purge_row(row)


def purge_row(row):
    """Delete the row; the post_delete hook deletes the derived object and gives the storage back."""
    row.delete()


def purge_for_card(kind, card):
    """The original photo was removed: its cut-out must not outlive it (a replaced photo makes it stale instead)."""
    own = owner(kind, card)
    row = row_for(*own) if own else None
    if row is not None:
        purge_row(row)


def release_deleted(instance, **_kwargs):
    """post_delete on CardPhotoCutout (also fires on card, account and tenant purge cascades)."""
    key, size, space_id = instance.cutout_key, instance.size_bytes, instance.makerspace_id
    if not key:
        return
    record_released_files(key)

    def _release():
        from apps.makerspaces.models import Makerspace
        delete_quietly(key)
        if space := Makerspace.objects.filter(pk=space_id).first():
            limits_usage.free_storage(space, size)
    transaction.on_commit(_release, robust=True)

def resume_stuck(limit=50):
    """Sweep for broker loss: re-dispatch queued rows nobody is working and abandoned running ones."""
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.makerspaces.servability import servable_q
    from apps.operations.cloud_jobs import rotation
    from .switches import PHOTO_CUTOUT, live_holder_q
    from .tasks import dispatch_cutout
    # A closed space cannot claim its job, so leave it out. A frozen one cannot either and stays due: take turns.
    ids = rotation.take(CardPhotoCutout.objects.filter(live_holder_q(), servable_q("makerspace"),
        programme_card__isnull=True, makerspace_id__in=live_space_ids(PHOTO_CUTOUT), state__in=("queued", "running"),
        updated_at__lte=timezone.now() - timedelta(seconds=STALE_AFTER_SECONDS)), "photo-cutouts", limit)
    for cutout_id in ids:
        dispatch_cutout(cutout_id)
    return len(ids)
