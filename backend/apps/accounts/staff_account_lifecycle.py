"""Revoke and restore a staff row; disable or re-enable an account from /control/ (Q8).

A Space Manager no longer sets passwords, reactivates accounts or resets factors (#66,
Q9): the person signs in with their own account, an MFA reset follows S-A's rule
(``mfa_reset``), and turning a whole ACCOUNT off is a superadmin ``/control/`` action
(``disable_account``) behind control step-up. Revoking a staff row ends only that staff
authority: the person's member features keep working, and their staff device grants in
that space are revoked (``services_staff_grants``).
"""

from contextlib import contextmanager

from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.accounts.staff_account_policy import (
    check_staff_quota, protect_last_manager, require_authority, scoped_space, staff_write, target_row,
)
from apps.audit.services import record
from apps.core.lock_order import enter_pii_fence, lock_makerspaces, lock_makerspace_rows
from apps.makerspaces import limits
from apps.makerspaces.models import MakerspaceMembership


def _reason(reason, default):
    if not isinstance(reason, str) or len(reason) > 200:
        raise ValidationError({"reason": gettext("Use at most 200 characters.")})
    return reason.strip() or default


def _revoke_row(actor, space, row, reason):
    from apps.accounts.services_staff_grants import revoke_staff_grants

    row.status, row.revoked_at, row.revoked_by = "revoked", timezone.now(), actor
    row.revocation_reason = reason
    row.save(update_fields=["status", "revoked_at", "revoked_by", "revocation_reason"])
    from apps.accounts.authority_notices import record as notice
    notice(actor, row.user, "staff_role_revoked", makerspace=space, subject=row, revision=row.revoked_at)
    revoke_staff_grants(row.user, space.pk, reason="staff_role.revoked", actor=actor)
    record(actor, "staff_role.revoked", makerspace=space, target=row.user,
           meta={"membership_id": row.pk, "reason": reason})
    from apps.card_designs.staff_card_hooks import after_access_ended  # O-B4: the staff card ends with the access
    after_access_ended(actor, row)


def revoke(actor, space_id, membership_id, *, reason=""):
    reason = _reason(reason, "Staff role revoked")
    with staff_write(space_id):
        space, actor = scoped_space(actor, space_id, lock=True)
        row = target_row(space, membership_id, lock=True, actor=actor)
        require_authority(actor, space, target=row.user)
        if row.status != "active":
            raise ValidationError({"detail": gettext("This staff row is already revoked.")})
        protect_last_manager(space, row)
        _revoke_row(actor, space, row, reason)
    return target_row(space, row.pk)


def restore(actor, space_id, membership_id):
    with staff_write(space_id):
        space, actor = scoped_space(actor, space_id, lock=True)
        row = target_row(space, membership_id, lock=True, actor=actor)
        require_authority(actor, space, target=row.user)
        if row.status == "active":
            raise ValidationError({"detail": gettext("This staff row is already active.")})
        user = User.objects.select_for_update().get(pk=row.user_id)
        if not user.is_active or user.access_status != User.AccessStatus.ACTIVE or user.deletion_requested_at:
            raise ValidationError({"detail": gettext("This account is disabled or restricted.")})
        if user.is_walk_in:
            raise ValidationError({"detail": gettext("Staff roles are granted to an active personal account.")})
        check_staff_quota(space, adding=0)  # 527: a retained staff row already owns its slot
        row.status, row.revoked_at, row.revoked_by, row.revocation_reason = "active", None, None, ""
        row.save(update_fields=["status", "revoked_at", "revoked_by", "revocation_reason"])
        record(actor, "staff_role.restored", makerspace=space, target=user, meta={"membership_id": row.pk})
        from apps.card_designs.staff_card_hooks import after_roles_changed  # O-B4: auto-issue when switched on
        after_roles_changed(actor, row)
        from apps.accounts.staff_role_notices import notify_granted
        notify_granted(row)
    return target_row(space, row.pk)


def _require_superadmin(actor, target):
    from apps.accounts.platform_authority import is_platform_superadmin
    from apps.accounts.staff_identity import is_person

    if not is_platform_superadmin(actor):
        raise PermissionDenied(gettext("Only the platform administrator disables accounts."))
    if not is_person(target):
        raise PermissionDenied(gettext("Only a personal account is disabled here."))


def disable_account(actor, user_id, *, reason=""):
    """Superadmin only: the account stops signing in everywhere; nothing is deleted.

    Every session and device grant is revoked and every active staff row is revoked
    (audited per space). Community memberships, history and money stay as they are.
    Superadmin authority outranks the last-manager rule: a space left without a manager
    is still managed by the superadmin (#110).
    """
    reason = _reason(reason, "Account disabled by the platform administrator")
    from apps.accounts.credential_revocation import revoke_all_credentials
    from apps.accounts.credential_locks import lock_credentials

    from apps.accounts.staff_account_policy import TENANT_GATED, StaffRoleRefused
    from apps.tenant_migration.gate_errors import SourceMigrationGateError
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    target = User.objects.get(pk=user_id)
    _require_superadmin(actor, target)
    with transaction.atomic():
        spaces = MakerspaceMembership.staff_tracks.filter(user=target, status="active").values_list(
            "makerspace_id", flat=True)
        try:
            for space_id in sorted(set(spaces)):
                assert_write_allowed(space_id)
        except SourceMigrationGateError:
            raise StaffRoleRefused(TENANT_GATED, gettext("A makerspace of this person is temporarily read-only.")) from None
        notice_ids = _access_notice_spaces(target.pk) | set(spaces)
        _lock_access_notice_spaces(notice_ids)
        revoke_all_credentials(target, reason="account.disabled", actor=actor)
        target = lock_credentials(target)
        if not target.is_active:
            raise ValidationError({"detail": gettext("This account is already disabled.")})
        target.is_active = False
        target.save(update_fields=["is_active"])
        rows = MakerspaceMembership.staff_tracks.select_related("makerspace").filter(user=target, status="active")
        for row in rows.order_by("makerspace_id"):
            _revoke_row(actor, row.makerspace, row, reason)
        record(actor, "account.disabled", target=target, meta={"reason": reason})
    return target


def _access_notice_spaces(user_id):
    from apps.accounts.authority_summary_notices import access_tenant_ids
    from apps.integrations.security_purpose import media_tenant_ids
    from apps.tenant_rls.context import capability_context

    with capability_context("notification_fanout", label="global-authority-summaries"):
        return access_tenant_ids(user_id) | media_tenant_ids(user_id)


def _lock_access_notice_spaces(tenant_ids):
    from apps.tenant_rls.context import capability_context

    enter_pii_fence(tenant_ids)
    with capability_context("notification_fanout", label="global-authority-summaries"):
        lock_makerspaces(tenant_ids, role="pii_write", serialize=True)


class _StandingChanged(Exception):
    pass


@contextmanager
def lock_standing(user_id):
    """Lock affected spaces before the person, as membership writers do."""
    from apps.accounts.credential_locks import lock_credentials

    community = MakerspaceMembership.objects.filter(user_id=user_id, status="active")
    staff = MakerspaceMembership.staff_tracks.filter(user_id=user_id)

    def space_ids(rows):
        return set(rows.values_list("makerspace_id", flat=True))

    while True:
        ids = space_ids(community) | space_ids(staff)
        notice_ids = ids | _access_notice_spaces(user_id)
        try:
            with transaction.atomic():
                _lock_access_notice_spaces(notice_ids)
                spaces = {space.pk: space for space in lock_makerspace_rows(ids, role="pii_write", no_key=True).order_by("pk")}
                try:
                    user = lock_credentials(user_id)
                except User.DoesNotExist as exc:
                    raise NotFound() from exc
                community_ids, staff_ids = space_ids(community), space_ids(staff)
                if (not (community_ids | staff_ids) <= spaces.keys()
                        or not _access_notice_spaces(user_id) <= notice_ids):
                    raise _StandingChanged
                yield user, [spaces[pk] for pk in sorted(community_ids)], [spaces[pk] for pk in sorted(staff_ids)]
                return
        except _StandingChanged:
            continue


def record_in_spaces(actor, user, before, *spaces):
    """One row in the log of every space the person belongs to: a restriction changes who a space can lend to
    (persona-fx-setup F10). The platform's reason may name another space, so it stays in the platform's own row."""
    for space in {space.pk: space for space in spaces}.values():
        if user.access_status == User.AccessStatus.ACTIVE:
            record(actor, "user.access_restored", makerspace=space, target=user,
                   meta={"from": before, "to": user.access_status})
        else:
            record(actor, "user.access_restricted", makerspace=space, target=user,
                   meta={"from": before, "to": user.access_status})


def restore_standing(actor, user, community_spaces, staff_spaces):
    from apps.accounts.principal_guards import refuse_anonymous_requester_access_mutation

    refuse_anonymous_requester_access_mutation(user)
    if user.is_active and user.access_status != User.AccessStatus.ACTIVE:
        for space in staff_spaces:
            limits.check_quota(space, "staff", adding=0)
        for space in community_spaces:
            limits.check_quota(space, "members", adding=1)
    previous = {"from": user.access_status, "previous_reason": user.restriction_reason}
    user.access_status, user.restriction_reason = User.AccessStatus.ACTIVE, ""
    user.save(update_fields=["access_status", "restriction_reason"])
    record(actor, "user.access_restored", target=user, meta={**previous, "to": user.access_status})
    record_in_spaces(actor, user, previous["from"], *community_spaces, *staff_spaces)


def enable_account(actor, user_id):
    """Undo disabling an account. Staff roles still need their individual restore."""
    from apps.accounts.account_obligations import AccountDeletionPending

    with lock_standing(user_id) as (target, community_spaces, _staff_spaces):
        _require_superadmin(actor, target)
        if target.deletion_requested_at or target.deletion_purge_after or target.purge_started_at or target.account_purged_at:
            raise AccountDeletionPending()
        if target.is_active:
            raise ValidationError({"detail": gettext("This account is already enabled.")})
        if target.access_status == User.AccessStatus.ACTIVE:
            for space in community_spaces:
                limits.check_quota(space, "members", adding=1)
        target.is_active = True
        target.save(update_fields=["is_active"])
        record(actor, "account.enabled", target=target)
    return target
