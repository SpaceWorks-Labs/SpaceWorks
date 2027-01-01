"""Stage B: one tenant boundary per scrub, platform identity last.

Every step covers every alias of the person (``actor_ids_for``: shells merged into
them), see ``account_purge_aliases``.
"""

from apps.integrations.notification_cutover import guarded

import logging
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from apps.accounts.account_deletion_discovery import _model, alias_tenant_ids
from apps.accounts.account_purge_aliases import purge_alias_globals, shred_account_keys
from apps.accounts.account_purge_scrub import scrub_email_logs, scrub_tenant
from apps.accounts.address_ownership import OwnAddresses, confirmed_address
from apps.accounts.audit_events import fingerprint
from apps.accounts.authority_notice_signals import lock_access_user
from apps.accounts.guest_record import keep_if_known, settle_guests
from apps.accounts.late_returns import clear_late_returns
from apps.accounts.models import User
from apps.accounts.models_account_purge import AccountPurgeObject, AccountPurgeProgress, AppleRevocation
from apps.accounts.repeating_ends import end_for_deleted_accounts, end_repeating
from apps.audit import services as audit
from apps.backup.capture_managers import every_row
from apps.core.lock_order import lock_makerspace_rows
from apps.encryption.write_fence import lock_shared_pii_fences
from apps.tenant_migration.gate_runtime import fanout_tenant_write

logger = logging.getLogger(__name__)


def deleted_username(user):
    return user.deletion_username or user.username


@guarded()
def purge_account(user_id, counts):
    # This global-only preparation commits before acquiring any tenant locks.
    # It also recovers departures recorded before Stage B was installed.
    with transaction.atomic():
        # FOR UPDATE: no space can add a row that names the person while the question below is asked. The spaces are
        # locked first, as `keep_if_known` may write `is_active`.
        user = lock_access_user(user_id, no_key=False)
        if (user is None or user.account_kind != "member" or user.account_purged_at or not user.deletion_requested_at or not user.deletion_purge_after
                or user.deletion_purge_after > timezone.now()):
            return
        if keep_if_known(user):
            return
        if not user.purge_started_at:
            user.purge_started_at = timezone.now()
            user.save(update_fields=["purge_started_at"])
            audit.record(None, "account.purge_started", target=user)
        if not user.deletion_username:
            user.deletion_username = "deleted_" + uuid4().hex
            user.save(update_fields=["deletion_username"])
        # Under the same lock, so a space that turns up later is never scrubbed on an answer that did not cover it.
        expected = alias_tenant_ids(user) | set(AccountPurgeProgress.objects.filter(user=user)
                                                .values_list("makerspace_id", flat=True))
    for tenant in sorted(expected):
        try:
            with fanout_tenant_write(tenant, operation="account_purge", counts=counts) as allowed:
                if not allowed:
                    continue
                _scrub(user_id, tenant)
                from apps.accounts.account_purge_objects import drain
                drain(user, tenant)
                _finish_tenant(user_id, tenant)
        except Exception as exc:
            counts["failed"] += 1
            logger.warning("account_tenant_purge_failed", extra={
                "user_id": user_id, "makerspace_id": tenant, "error_type": type(exc).__name__,
            })
    _finish_global(user_id, expected, counts)


def _scrub(user_id, tenant):
    from apps.accounts.staff_identity import actor_ids_for
    from apps.events.profile_photos.purge_scope import presentation_purge_scope
    from apps.integrations.notification_privacy import lock_account_deliveries

    aliases = actor_ids_for(User.objects.get(pk=user_id))
    with presentation_purge_scope(tenant, profile_owners=aliases) as clear_presentations, transaction.atomic():
        lock_shared_pii_fences((tenant,))
        space = lock_makerspace_rows((tenant,), role="write", archived_cleanup=(tenant,)).get()
        user = User.objects.select_for_update(no_key=True).get(pk=user_id)
        if user.account_kind != "member" or not user.deletion_requested_at or user.account_purged_at:
            return
        progress = AccountPurgeProgress.objects.filter(user=user, makerspace=space)
        if progress.filter(done_at__isnull=False).exists():
            return
        if actor_ids_for(user) != aliases:
            raise RuntimeError("Account purge scope changed.")
        lock_account_deliveries(aliases, tenant, purge_push=True)
        clear_presentations(None)
        own = OwnAddresses(user)
        end_repeating(aliases, (tenant,), actor=None, own=own)
        scrub_tenant(user, tenant, username=deleted_username(user), own=own)
        progress.get_or_create(user=user, makerspace=space)
        audit.record(None, "account.tenant_identity_scrubbed", makerspace=space, target=user)


def _finish_tenant(user_id, tenant):
    with transaction.atomic():
        space = lock_makerspace_rows((tenant,), role="write", archived_cleanup=(tenant,)).get()
        user = User.objects.select_for_update(no_key=True).get(pk=user_id)
        progress = AccountPurgeProgress.objects.select_for_update().get(user=user, makerspace=space)
        if progress.done_at or AccountPurgeObject.objects.filter(
            user=user, makerspace=space, quota_released_at__isnull=True,
        ).exists():
            return
        progress.done_at = timezone.now()
        progress.save(update_fields=["done_at"])
        audit.record(None, "account.tenant_purged", makerspace=space, target=user)


def _ready(user, expected):
    if user.account_kind != "member" or not user.deletion_requested_at or user.account_purged_at:
        return False
    done = set(AccountPurgeProgress.objects.filter(user=user, done_at__isnull=False)
               .values_list("makerspace_id", flat=True))
    if not (expected | alias_tenant_ids(user)).issubset(done):
        return False
    return not AppleRevocation.objects.filter(user=user, done_at__isnull=True).exists()


def _finish_global(user_id, expected, counts):
    from apps.accounts.staff_account_lifecycle import _access_notice_spaces, _lock_access_notice_spaces

    if not _ready(User.objects.get(pk=user_id), expected):
        return
    # Destroying the account keys takes its own fences, so it runs before the final
    # transaction; restore is already fenced by purge_started_at.
    if not shred_account_keys(User.objects.get(pk=user_id)):
        counts["failed"] += 1
        return
    with transaction.atomic():
        spaces = expected | alias_tenant_ids(User.objects.get(pk=user_id)) | _access_notice_spaces(user_id)
        _lock_access_notice_spaces(spaces)
        # The scrub replaces the unique username, so it needs FOR UPDATE from the start.
        user = User.objects.select_for_update().get(pk=user_id)
        if not _ready(user, expected) or not (alias_tenant_ids(user) | _access_notice_spaces(user_id)) <= spaces:
            return
        aliases, address = purge_alias_globals(user, _global_rows), confirmed_address(user)
        values = dict.fromkeys(("email", "phone", "phone_e164", "first_name", "last_name",
                               "telegram_user_id", "deletion_email_ciphertext",
                               "deletion_username", "restriction_reason"), "")
        values.update(username=deleted_username(user), display_name="Deleted member", email_verified_at=None,
                      phone_verified_at=None, self_registered_at=None, last_login=None,
                      account_purged_at=timezone.now())
        if user.is_active:
            values["is_active"] = False
        for key, value in values.items():
            setattr(user, key, value)
        user.save(update_fields=list(values))
        audit.record(None, "account.purged", target=user, meta={
            "aliases": aliases, "previous_email_hash": fingerprint(address) if address else ""})
        counts["purged"] += 1


def _global_rows(user):
    from apps.accounts.models import (EmailVerificationChallenge, PhoneVerificationChallenge,
                                     PasswordResetEnvelope, SocialIdentity, MFAChallenge, AccountRestoreIntent,
                                     DeviceActivityDay, WebSessionActivityDay)
    installation = _model("notifications.BrowserFirebaseInstallation")
    if installation is not None:
        every_row(installation).filter(user=user).delete()
    EmailVerificationChallenge.objects.filter(user=user).delete()
    PhoneVerificationChallenge.objects.filter(user=user).delete()
    MFAChallenge.objects.filter(user=user).delete()
    AccountRestoreIntent.objects.filter(user=user).delete()
    PasswordResetEnvelope.objects.filter(user=user).delete()
    SocialIdentity.objects.filter(user=user).delete()
    for label in ("accounts.WebAuthnCredential", "accounts.WebAuthnCeremony", "accounts.StaffMfaGrace",
                  "accounts.KnownDevice", "accounts.KnownNetwork", "accounts.SecurityAlert"):  # S-B
        every_row(_model(label)).filter(user=user).delete()
    # #196 person bearers (already revoked at departure) and their library-owned OAuth rows.
    for label in ("apiclients.PersonalAccessToken", "apiclients.OAuthConsent",
                  "oauth2_provider.RefreshToken", "oauth2_provider.AccessToken", "oauth2_provider.IDToken",
                  "oauth2_provider.Grant", "oauth2_provider.DeviceGrant"):
        model = _model(label)
        if model is not None:
            every_row(model).filter(user=user).delete()
    # Includes unselected (NULL-makerspace) activity. Wait for every tenant gate
    # before removing this grant-owned history; the revoked grants themselves stay.
    DeviceActivityDay.objects.filter(grant__user=user).delete()
    WebSessionActivityDay.objects.filter(user=user).delete()  # incl. unselected (NULL-makerspace) rows
    # The global profile (decision 305) is account-level: its rows go with the account and its public
    # image objects are deleted after commit (best effort; a failed delete leaves an unreferenced object).
    from apps.makerspaces.account_profile_purge import purge_account_profile
    purge_account_profile(user)
    from apps.accounts.profile_photo_storage import remove as remove_profile_photo
    remove_profile_photo(user, audit_removal=False)
    # Platform-addressed logs have no tenant gate. Tenant logs were scrubbed above.
    scrub_email_logs(user, None, OwnAddresses(user))
    for label in ("integrations.PushDevice", "notifications.NotificationInboxRow"):
        model = _model(label)
        if model is not None:
            every_row(model).filter(user=user, makerspace__isnull=True).delete()


def purge_deleted_accounts():
    from apps.accounts.apple_revocation import sweep_revocations
    sweep_revocations()
    counts = {"purged": 0, "skipped": 0, "failed": 0}
    try:
        end_for_deleted_accounts(counts, without=settle_guests(counts))
    except Exception as exc:
        counts["failed"] += 1
        logger.warning("account_repeating_end_failed", extra={"error_type": type(exc).__name__})
    ids = User.objects.filter(account_kind="member", deletion_requested_at__isnull=False, deletion_purge_after__lte=timezone.now(),
                              account_purged_at__isnull=True).values_list("pk", flat=True)
    for pk in ids.iterator():
        try:
            purge_account(pk, counts)
        except Exception as exc:
            counts["failed"] += 1
            logger.warning("account_purge_failed", extra={"user_id": pk, "error_type": type(exc).__name__})
    try:
        clear_late_returns(counts)
    except Exception as exc:
        counts["failed"] += 1
        logger.warning("account_late_returns_failed", extra={"error_type": type(exc).__name__})
    return counts
