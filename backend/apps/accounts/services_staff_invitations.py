"""Staff-role invitations by email (one account per person, #63).

An invitation binds an email address, a role snapshot and a machine-scope snapshot. It
never creates an account: the invitee redeems it while signed in to their own account,
whose email must equal the invitation address and pass a fresh emailed code
(``staff_invitation_acceptance``). Accepting creates the person's staff-track row.
The link goes to the invitee only; it is never returned to the inviter.
"""

from django.utils.translation import gettext
import secrets
from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.security_not_me_left import is_dead
from apps.accounts import audit_events, rbac
from apps.accounts.mfa_challenges import digest
from apps.accounts.models import StaffInvitation
from apps.accounts.session_issuance import lock_session_user
from apps.accounts.staff_account_policy import require_authority, scoped_space, staff_write
from apps.audit.services import record
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.makerspaces.secrets import encrypt_value
from apps.makerspaces.staff_limits import limits_of, narrow_invitations


def scoped(actor):
    return rbac.scope_by_action(actor, rbac.Action.MANAGE_MAKERSPACE, StaffInvitation.objects.all())


def onboarding_available(space):
    return module_enabled(space, "email") and feature_enabled(space, "staff.invitations")


def authority(actor, space, roles=None):
    from apps.makerspaces.guards import require_feature, require_module

    require_authority(actor, space, roles=roles)
    require_module(space, "email")
    require_feature(space, "staff.invitations")


def snapshot(roles, machine_type_ids, machine_ids=(), limits=None):
    return {"limits_snapshot": dict(limits or {}),
            "role_snapshot": sorted(role.slug for role in roles),
            "machine_scope_snapshot": sorted(machine_type_ids),
            "machine_ids_snapshot": sorted(machine_ids),
            "granted_actions": sorted(set().union(*(set(role.granted_actions) for role in roles)))}


def _normalize(email):
    from django.core.exceptions import ValidationError as DjangoValidationError
    from django.core.validators import validate_email

    email = (email or "").strip().lower()
    try:
        validate_email(email)
    except DjangoValidationError as exc:
        raise ValidationError({"email": exc.messages}) from exc
    if len(email) > 254:
        raise ValidationError({"email": gettext("Use at most 254 characters.")})
    return email


def issue(actor, space_id, *, email, roles, machine_type_ids=(), machine_ids=(), expires_in_days=7):
    """Create an email invitation; returns ``(row, raw_token)``. Deliver after commit."""
    from apps.accounts.staff_account_services import resolve_machine_types, resolve_machines, resolve_roles

    email = _normalize(email)
    if type(expires_in_days) is not int or not 1 <= expires_in_days <= 30:
        raise ValidationError({"expires_in_days": gettext("Use 1 to 30 days.")})
    asked = actor  # as the request signed in; ``scoped_space`` reads the row again
    with staff_write(space_id):
        space, actor = scoped_space(actor, space_id, lock=True)
        roles = resolve_roles(space, roles)
        authority(actor, space, roles)
        scopes = resolve_machine_types(space, roles, machine_type_ids)
        machines = resolve_machines(space, roles, machine_ids)
        limits = limits_of(actor, space.pk)  # 2240: the new staff row never reaches further than the inviter
        now = timezone.now()
        fingerprint = _email_hmac(space, email)
        unclosed = StaffInvitation.objects.filter(
            makerspace=space, account__isnull=True, accepted_at__isnull=True, revoked_at__isnull=True,
        )
        for expired in unclosed.filter(email_hmac=fingerprint, expires_at__lte=now):
            expired.revoked_at = now
            expired.save(update_fields=["revoked_at"])
            record(actor, "staff_invitation.revoked", makerspace=space, target=expired, meta={"reason": "expired"})
        open_rows = unclosed.filter(expires_at__gt=now).order_by("pk")
        prior = open_rows.filter(email_hmac=fingerprint).first()
        if prior is None:
            prior = next((row for row in open_rows.filter(email_hmac="").iterator()
                          if row.email.strip().lower() == email), None)
        if prior is not None and is_dead(prior):  # "this wasn't me" ended it; the space could not be marked then
            prior.revoked_at = now
            prior.save(update_fields=["revoked_at"])
            record(actor, "staff_invitation.revoked", makerspace=space, target=prior,
                   meta={"reason": "account_secured"})
            prior = None
        if prior is not None:
            proposed = snapshot(roles, scopes, machines, limits)
            if any(getattr(prior, key) != value for key, value in proposed.items()):
                raise ValidationError({"code": "staff_invitation_already_open",
                                       "detail": gettext("Revoke the existing invitation before changing its roles.")})
            return prior, ""
        lock_session_user(asked)  # space, invitations, account: a session that has just ended sends nothing
        row, raw = _create(actor, space, email, roles, scopes, expires_in_days, machines, limits)
    return row, raw


def _email_hmac(space, email):
    from django.utils.crypto import salted_hmac
    return salted_hmac("staff_invitation.email", f"{space.pk}:{email.strip().lower()}", algorithm="sha256").hexdigest()


def _create(actor, space, email, roles, scopes, expires_in_days, machines=(), limits=None):
    raw = secrets.token_urlsafe(32)
    from django.db import IntegrityError, transaction
    try:
        with transaction.atomic():
            row = StaffInvitation.objects.create(
                account=None, makerspace=space, role=roles[0], email_ciphertext=encrypt_value(email),
                email_hmac=_email_hmac(space, email),
                token_digest=digest(raw), expires_at=timezone.now() + timedelta(days=expires_in_days),
                created_by=actor, credential_generation=0, **snapshot(roles, scopes, machines, limits),
            )
    except IntegrityError as exc:
        if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "uniq_open_staff_invite_email":
            raise
        raise ValidationError({"code": "staff_invitation_already_open",
                               "detail": gettext("An invitation to this address is already open.")}) from exc
    record(actor, "staff_invitation.sent", makerspace=space, target=row,
           meta={"roles": row.role_snapshot, "machine_type_ids": row.machine_scope_snapshot, "machine_ids": row.machine_ids_snapshot,
                 "email_hash": audit_events.fingerprint(email), "expires_at": row.expires_at.isoformat()})
    return row, raw


def _open_row(actor, space, invitation_id):
    rows = narrow_invitations(scoped(actor).filter(makerspace=space), actor, space.pk)
    row = get_object_or_404(rows.select_for_update(), pk=invitation_id)
    if row.accepted_at or row.revoked_at:
        raise ValidationError({"detail": gettext("This invitation is no longer open.")})
    return row


def resend(actor, space_id, invitation_id):
    """A fresh link for the same address and roles; the old link stops working."""
    asked = actor
    with staff_write(space_id):
        space, actor = scoped_space(actor, space_id, lock=True)
        row = _open_row(actor, space, invitation_id)
        lock_session_user(asked)  # as in ``issue``
        roles = list(space.roles.filter(slug__in=row.role_snapshot))
        authority(actor, space, roles)
        row.revoked_at = timezone.now()
        row.save(update_fields=["revoked_at"])
        record(actor, "staff_invitation.revoked", makerspace=space, target=row, meta={"reason": "resent"})
        new, raw = _create(actor, space, row.email, roles, row.machine_scope_snapshot, 7, row.machine_ids_snapshot,
                           row.limits_snapshot)
    return new, raw


def revoke(actor, space_id, invitation_id):
    with staff_write(space_id):
        space, actor = scoped_space(actor, space_id, lock=True)
        row = _open_row(actor, space, invitation_id)
        require_authority(actor, space, roles=list(space.roles.filter(slug__in=row.role_snapshot)))
        row.revoked_at = timezone.now()
        row.save(update_fields=["revoked_at"])
        record(actor, "staff_invitation.revoked", makerspace=space, target=row)
    return row
