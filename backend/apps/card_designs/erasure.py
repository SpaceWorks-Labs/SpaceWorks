"""Erase one person's cards in one space (account deletion, decisions 2025 and 2208).

Called from the account purge's tenant scrub, which a space restore re-runs for erased
accounts. Name, photo, extras and every stored file holding them go; the card's number,
dates and status stay. Money rows are never touched.

The caller holds the tenant's write and PII locks and a transaction. A storage failure
raises, so nothing claims a file is gone while it still exists, and the scrub is retried.
"""
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.core.lock_order import lock_audited_rows
from apps.evidence.storage import staging_key
from apps.makerspaces.limits_usage import free_storage

from .holders import erasures
from .lifecycle import queue_wallet_update
from .models import CardHolderExtras, CardJob, CardPhotoRequest, WalletPass
from .models_cutout import CardPhotoBatchItem, CardPhotoCutout
from .storage import delete

SCOPES = {"member_card": "member_cards", "programme_card": "id_programme", "event_card": "event",
          "staff_card": "staff_cards"}


def erase_for_user(user, makerspace_id, *, event_cards=()):
    """``event_cards``: cards of event places they took without signing in (decision 2334)."""
    for kind, erasure in sorted(erasures().items()):
        rows = erasure.owned(user.pk, makerspace_id)
        if kind == "event_card" and event_cards:
            rows = rows | rows.model.objects.filter(pk__in=event_cards, makerspace_id=makerspace_id)
        rows = rows.select_for_update(of=("self",)).order_by("pk")
        for card in rows:
            erase_card(kind, erasure, card)


def erase_card(kind, erasure, card, *, actor=None):
    holder = {kind: card}
    key = getattr(card, "photo_object_key", "")
    if key:
        delete(key)
        delete(staging_key(key))
        free_storage(card.makerspace, card.photo_size_bytes or 0)
        card.photo_object_key, card.photo_size_bytes = "", None  # redact blanks the stored columns
    for cutout in CardPhotoCutout.objects.filter(**holder):
        delete(cutout.cutout_key)
        cutout.delete()  # post_delete gives the storage back
    CardHolderExtras.objects.filter(**holder).delete()
    CardPhotoRequest.objects.filter(**holder).delete()
    _erase_job_files(kind, card)
    _erase_batch_files(kind, card)
    _void_passes(kind, card)
    erasure.redact(card)
    audit.record(actor, "card.holder_erased", makerspace=card.makerspace, target=card,
                 meta={"card_id": card.pk, "holder_kind": kind})


def _erase_job_files(kind, card):
    """Print sheets, ZIPs and wallet files that carry this card; an unfinished job is stopped."""
    jobs = lock_audited_rows(CardJob.objects.filter(
        makerspace_id=card.makerspace_id, scope=SCOPES[kind], targets__contains=[card.pk]), role="lock_only")
    for job in jobs.order_by("pk"):
        keys = [key for key in (*job.parts, job.result_key) if key]
        if job.finished and not keys and "save_url" not in job.params:
            continue
        for key in keys:
            delete(key)
        job.parts, job.result_key, job.result_size = [], "", 0
        job.params = {name: value for name, value in job.params.items() if name != "save_url"}
        if not job.finished:
            job.state, job.error_code = CardJob.State.CANCELLED, "holder_erased"
            job.finished_at, job.lease_until = timezone.now(), None
            audit.record(None, "card_job.cancelled", makerspace=card.makerspace, target=job,
                         meta={"job_id": job.pk, "kind": job.kind, "done": job.done, "failed": job.failed,
                               "error": job.error_code})
        job.save(update_fields=["parts", "result_key", "result_size", "params", "state", "error_code",
                                "finished_at", "lease_until"])


def _erase_batch_files(kind, card):
    """Bulk-uploaded photos of this person still waiting for review (the file name often is their name)."""
    items = CardPhotoBatchItem.objects.filter(
        Q(holder_id=card.pk) | Q(candidates__contains=[card.pk]),
        batch__makerspace_id=card.makerspace_id, batch__kind=kind)
    for item in items:
        delete(item.file_key)
        item.delete()  # post_delete gives the storage back


def _void_passes(kind, card):
    passes = WalletPass.objects.filter(**{kind: card})
    if passes.exists():
        passes.filter(voided_at__isnull=True).update(voided_at=timezone.now())
        queue_wallet_update(kind, card, force=True)
