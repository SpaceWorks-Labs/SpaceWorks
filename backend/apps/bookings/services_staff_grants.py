"""Booking target adapter for the shared audited, locked grant lifecycle."""

from django.db import transaction
from django.utils.translation import gettext
import logging

from rest_framework.exceptions import PermissionDenied

from apps.accounts.rbac import Action
from apps.audit import services as audit
from apps.core.lock_order import lock_domain_parent, lock_makerspace
from apps.makerspaces import resource_grants_services as lifecycle
from apps.makerspaces.guards import require_module_locked
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.resource_grant_locks import lock_tenant_authority

from . import booking_authority
from .booking_permissions import PERMISSIONS
from .models import BookableSpace
from .models_staff_grants import BookingSpaceStaffGrant, BookingSpaceStaffGrantInvite

logger = logging.getLogger(__name__)


def require_feature(space):
    if not feature_enabled(space.makerspace, "bookings.staff_grants"):
        from apps.makerspaces.guards import feature_off
        raise feature_off("bookings.staff_grants", "Booking staff grants are turned off.")


def _locked_target(target):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(target.makerspace_id)
    locked = lock_domain_parent((target.makerspace_id,), BookableSpace.objects.all(), role="write").get(pk=target.pk)
    locked.makerspace = require_module_locked(locked.makerspace_id, "bookings")
    if not booking_authority._servable(locked):
        raise PermissionDenied()
    require_feature(locked)
    return locked


ADAPTER = lifecycle.GrantAdapter(
    grant_model=BookingSpaceStaffGrant, invite_model=BookingSpaceStaffGrantInvite,
    permissions=PERMISSIONS, namespace="bookings", audit_prefix="booking.staff_grant",
    target=lambda row: row.space, lock_target=_locked_target,
    scope=lambda space: {"makerspace_id": space.makerspace_id, "space": space},
    can_manage=booking_authority.can_manage_grants, can=booking_authority.can,
    active=booking_authority.active, lock_authority=lock_tenant_authority,
    limit_action=Action.MANAGE_BOOKINGS,
)


def create_invite(target, *, actor, permissions, email="", send_email=False, delivery=None):
    def send(row, address, token):
        accepted = _send_invite(row, address, token)
        if delivery is not None:
            delivery["email_sent"] = accepted

    return lifecycle.create_invite(ADAPTER, target, actor=actor, permissions=permissions,
                                   email=email, send=send if send_email else None)


def update_permissions(grant, *, actor, permissions):
    return lifecycle.update_permissions(ADAPTER, grant, actor=actor, permissions=permissions)


def revoke_grant(grant, *, actor):
    return lifecycle.revoke_grant(ADAPTER, grant, actor=actor)


def revoke_invite(invite, *, actor):
    return lifecycle.revoke_invite(ADAPTER, invite, actor=actor)


def redeem_invite(token, *, actor, makerspace_id=None):
    return lifecycle.redeem_invite(ADAPTER, token, actor=actor, makerspace_id=makerspace_id)


def _send_invite(row, email, token):
    from urllib.parse import quote
    from apps.integrations.dispatch_outbox import dispatch_email
    from apps.makerspaces.platform import member_area_url

    dispatched = False
    try:
        base = member_area_url(row.makerspace).split("/m/", 1)[0].removesuffix("/member")
        link = f"{base.rstrip('/')}/staff/booking-invite#token={quote(token)}"
        log = dispatch_email(to_email=email, subject=gettext("Booking resource staff invitation"),
                       text_body=gettext('Accept your resource staff invitation: {link}').format(link=link),
                       makerspace=row.makerspace, persist_body=False, sync=True,
                       stream="bookings", event="booking_staff_invitation", audience="staff")
        from apps.integrations.transient_mail import accepted
        email_accepted = accepted(log)
        dispatched = True
    except Exception:
        email_accepted = False
    if not email_accepted:
        logger.error("booking_staff_invitation_email_failed", extra={"invite_id": row.pk})
        try:
            with transaction.atomic():  # after the commit: the row is a write of its own
                lock_makerspace(row.makerspace_id, role="write", no_key=True)
                audit.record(row.created_by, "booking.staff_grant_email_failed", makerspace=row.makerspace,
                             target=row, meta={"invite_id": row.pk})
        except Exception:
            # The space may be closed by now. The answer still carries the token, which is shown only once.
            logger.error("booking_staff_invitation_audit_failed", extra={"invite_id": row.pk}, exc_info=True)
    if dispatched:
        try:
            from apps.integrations.invite_chat import dispatch_invite_chat  # X37: chat beside email
            dispatch_invite_chat(row.makerspace, feature="bookings", invite=row, email=email,
                                 label="You are invited to help run a bookable space", link=link)
        except Exception:
            logger.error("booking_staff_invitation_chat_failed", extra={"invite_id": row.pk})
    return email_accepted
