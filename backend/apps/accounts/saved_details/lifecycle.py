"""Reviewed erasure adapter and repeatable all-version object cleanup."""
from contextlib import suppress
from datetime import timedelta
import logging

from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.encryption.account_services import revoke_account_keys
from apps.encryption.account_write_fence import AccountKeyChanged, account_write
from apps.operations.cloud_jobs import bounded
from apps.operations.sweep_isolation import keep_going

from . import storage
from .models import (
    AccountSavedDetailsExportJob, MemberSavedAsset, MemberSavedDetail,
    SavedDetailCommandReceipt, SavedDetailUpdateIntent, SavedDetailsObjectCleanup,
)

logger = logging.getLogger(__name__)


def erase_account_vault(user_id, *, actor):
    """Called ONLY by the reviewed account-erasure workflow before User removal.

    Independently submitted event sources/copies are deliberately outside this
    account adapter. The caller owns account deletion authorization and confirms
    the disclosure that submitted evidence follows its separate retention policy.
    """
    from apps.encryption.account_models import PiiAccountWriteFence
    if PiiAccountWriteFence.objects.filter(user_id=user_id, state="erased").exists():
        return  # successful prior erasure retained only FK-free cleanup receipts
    from apps.accounts.erasure_hooks import erasure_scope
    try:
        # The erasure scope locks any event parents before the vault takes the user lock.
        with erasure_scope(user_id, actor=actor):
            _erase_vault_locked(user_id, actor=actor)
    except AccountKeyChanged:
        # A concurrent successful erase may have won while this call waited.
        if not PiiAccountWriteFence.objects.filter(user_id=user_id, state="erased").exists():
            raise


def _erase_vault_locked(user_id, *, actor):
    from apps.accounts.models import User
    from apps.encryption.account_models import AccountPiiKey, PiiAccountWriteFence
    owner = User.objects.select_for_update().get(pk=user_id)
    PiiAccountWriteFence.objects.get_or_create(user_id=user_id)
    list(AccountPiiKey.objects.select_for_update().filter(user_id=user_id).order_by("version"))
    assets = list(MemberSavedAsset.objects.select_for_update().filter(user_id=user_id).order_by("pk"))
    jobs = list(AccountSavedDetailsExportJob.objects.select_for_update().filter(user_id=user_id).order_by("pk"))
    keys = [key for asset in assets for key in (asset.object_key, asset.staging_key, asset.verification_key)]
    keys.extend(key for asset in assets for key in asset.cleanup_keys)
    keys.extend(job.object_key for job in jobs)
    keys.extend(key for job in jobs for key in job.cleanup_keys)
    if keys:
        SavedDetailsObjectCleanup.objects.create(object_keys=keys, next_attempt_at=timezone.now())
    # Epoch is revoked before releasing the fence; all later prepared intent
    # insertions fail. Rows are erased in this same transaction.
    SavedDetailUpdateIntent.objects.filter(user_id=user_id).delete()
    SavedDetailCommandReceipt.objects.filter(user_id=user_id).delete()
    MemberSavedDetail.objects.filter(user_id=user_id).delete()
    MemberSavedAsset.objects.filter(user_id=user_id).delete()
    AccountSavedDetailsExportJob.objects.filter(user_id=user_id).delete()
    revoke_account_keys(user_id, actor=actor, erase=True)
    record(actor, "account.saved_details_erased", target=owner)


def run_object_cleanup(receipt_id):
    receipt = SavedDetailsObjectCleanup.objects.filter(pk=receipt_id).first()
    if receipt is None or receipt.next_attempt_at > timezone.now():
        return
    try:
        storage.delete_keys(receipt.object_keys)
    except Exception:
        # Never log private object keys or owner values. Keep durable retry data.
        logger.warning("Account object cleanup requires retry", extra={"cleanup_id": str(receipt_id)})
        SavedDetailsObjectCleanup.objects.filter(pk=receipt_id).update(next_attempt_at=timezone.now() + timedelta(hours=12))
        return
    SavedDetailsObjectCleanup.objects.filter(pk=receipt_id).update(
        completed_at=timezone.now(), next_attempt_at=timezone.now() + timedelta(hours=6))
    # Re-delete indefinitely: a pre-erasure worker/presign may finish late.
    owners = MemberSavedAsset.objects.filter(
        object_key__in=receipt.object_keys, state="deleting",
    ).values_list("user_id", flat=True).distinct()
    for user_id in sorted(owners):
        with account_write(user_id):
            from apps.accounts.models import User
            actor = User.objects.select_for_update().filter(pk=user_id).first()
            if actor is None:
                continue  # account erasure already removed its live asset rows
            assets = MemberSavedAsset.objects.select_for_update().filter(
                user_id=user_id, object_key__in=receipt.object_keys, state="deleting",
            ).order_by("pk")
            for asset in assets:
                asset.state, asset.version = "deleted", asset.version + 1
                asset.save(update_fields=["state", "version", "updated_at"])
                record(actor, "account.saved_resume_cleanup_completed", target=asset)


def expire_exports():
    from apps.accounts.models import User

    pending = AccountSavedDetailsExportJob.objects.filter(expires_at__lte=timezone.now()).exclude(state="expired")
    for job in bounded.page(pending, "saved_details_expired_exports"):
        # AccountKeyChanged: permanent erasure won the account fence and already collected the export.
        with (keep_going("accounts.saved_details_export_expiry", export_id=str(job.pk)),
              suppress(AccountKeyChanged), account_write(job.user_id)):
            actor = User.objects.select_for_update().filter(pk=job.user_id).first()
            current = AccountSavedDetailsExportJob.objects.select_for_update().exclude(state="expired").filter(pk=job.pk).first()
            if actor is None or current is None:
                continue
            keys = list(dict.fromkeys([current.object_key, *current.cleanup_keys]))
            SavedDetailsObjectCleanup.objects.create(object_keys=keys, next_attempt_at=timezone.now())
            current.state = "expired"
            current.save(update_fields=["state"])
            record(actor, "account.saved_details_export_expired", target=current)


def expire_intents_and_receipts():
    """No decryption/key broker required to remove expired payloads."""
    from apps.accounts.models import User

    now = timezone.now()
    pending = SavedDetailUpdateIntent.objects.filter(state="pending", expires_at__lte=now)
    for candidate in bounded.page(pending, "saved_details_expired_intents"):
        with (keep_going("accounts.saved_details_intent_expiry", intent_id=str(candidate.pk)),
              suppress(AccountKeyChanged), account_write(candidate.user_id)):
            actor = User.objects.select_for_update().filter(pk=candidate.user_id).first()
            row = SavedDetailUpdateIntent.objects.select_for_update().filter(pk=candidate.pk, state="pending").first()
            if actor is None or row is None:
                continue
            row.state, row.failure_code = "failed", "save_intent_expired"
            row.encrypted_payload, row.completed_at = "", now
            row.field_status = {name: {"state": "failed", "code": row.failure_code} for name in row.chosen_fields}
            row.save(update_fields=["state", "failure_code", "encrypted_payload", "completed_at", "field_status"])
            record(actor, "account.saved_detail_intent_expired", target=row)

    cutoff = now - timedelta(days=30)
    stale_receipts = SavedDetailCommandReceipt.objects.filter(created_at__lt=cutoff)
    stale_intents = SavedDetailUpdateIntent.objects.filter(completed_at__lt=cutoff)
    owners = User.objects.filter(
        Q(pk__in=stale_receipts.values("user_id")) | Q(pk__in=stale_intents.values("user_id")),
    ).values_list("pk", flat=True)
    for user_id in bounded.page(owners, "saved_details_old_receipt_owners"):
        with (keep_going("accounts.saved_details_old_receipts", user_id=user_id),
              suppress(AccountKeyChanged), account_write(user_id)):
            stale_receipts.filter(user_id=user_id).delete()
            stale_intents.filter(user_id=user_id).delete()
