"""Lost and found (decision 980): log, edit, claim request, hand over, dispose. Locked, gated and audited.

Gated by the `membership` module and the `membership.lost_found` switch (404 when off; rows kept). Staff need
`manage_members`; members read unclaimed items and raise a claim request, which changes no status. An item only
moves forward: found -> claimed (handed over) or found -> disposed. Audit meta carries ids only, never the text.
"""
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.guards import feature_off, module_off, require_module_locked
from apps.makerspaces.member_unit_scope import require_user_in_scope
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_lost_found import LostFoundItem
from apps.makerspaces.platform import feature_enabled, module_enabled

FEATURE = "membership.lost_found"
EDITABLE = ("description", "details", "found_on", "found_location")


def board_on(space):
    return module_enabled(space, "membership") and feature_enabled(space, FEATURE)


def require_board(space):
    if not module_enabled(space, "membership"):
        raise module_off("membership")
    if not feature_enabled(space, FEATURE):
        raise feature_off(FEATURE)
    return space


def _staff_space(actor, space_id):
    space = require_module_locked(space_id, "membership")
    require_board(space)
    if not rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk):
        raise PermissionDenied()
    return space


def _locked(space, pk):
    item = LostFoundItem.objects.select_for_update().filter(pk=pk, makerspace=space).first()
    if item is None:
        raise Http404
    return item


def _require_found(item):
    if item.status != LostFoundItem.Status.FOUND:
        raise ValidationError({"detail": gettext("This item has already been %(status)s.") % {"status": item.status}})


def log_item(actor, space_id, values):
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        item = LostFoundItem.objects.create(makerspace=space, logged_by=actor,
                                            **{key: values[key] for key in EDITABLE if key in values})
        audit.record(actor, "lost_found.logged", makerspace=space, target=item,
                     meta={"item_id": item.pk, "found_on": item.found_on.isoformat()})
    return item


def update_item(actor, space_id, pk, values):
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        item = _locked(space, pk)
        _require_found(item)
        moved = sorted(key for key in EDITABLE if key in values and getattr(item, key) != values[key])
        if not moved:
            return item
        for key in moved:
            setattr(item, key, values[key])
        item.save(update_fields=[*moved, "updated_at"])
        audit.record(actor, "lost_found.updated", makerspace=space, target=item,
                     meta={"item_id": item.pk, "fields": moved})
    return item


def _require_claimant_scope(actor, item):
    if item.claim_requested_by_id is not None:
        require_user_in_scope(actor, item.makerspace_id, item.claim_requested_by_id, rbac.Action.MANAGE_MEMBERS)


def hand_over(actor, space_id, pk, *, member_user_id=None, name=""):
    """Staff hand the item to a member of this space or to a named visitor."""
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        item = _locked(space, pk)
        _require_found(item)
        _require_claimant_scope(actor, item)
        member_user_id = member_user_id or (item.claim_requested_by_id if not name else None)
        claimant = None
        if member_user_id:
            require_user_in_scope(actor, space.pk, member_user_id, rbac.Action.MANAGE_MEMBERS)
            claimant = MakerspaceMembership.objects.select_related("user").filter(
                makerspace=space, user_id=member_user_id, status="active").first()
            if claimant is None:
                raise ValidationError({"claimed_by": gettext("That person is not an active member here.")})
        if claimant is None and not name.strip():
            raise ValidationError({"claimed_by_name": gettext("Say who collected it.")})
        item.status, item.claimed_at = LostFoundItem.Status.CLAIMED, timezone.now()
        item.claimed_by = claimant.user if claimant else None
        item.claimed_by_name = "" if claimant else name.strip()[:80]
        item.resolved_by = actor
        item.save(update_fields=["status", "claimed_at", "claimed_by", "claimed_by_name", "resolved_by", "updated_at"])
        audit.record(actor, "lost_found.claimed", makerspace=space, target=item, meta={
            "item_id": item.pk, "to_member": claimant is not None})
        _tell_pending_claimant(item)
    return item


def _tell_pending_claimant(item):
    """Somebody who asked for an item that now went elsewhere is not left waiting (d15 review)."""
    if item.claim_requested_by_id is None or item.claim_requested_by_id == getattr(item.claimed_by, "pk", None):
        return
    from .notifications_lost_found import notify_closed_claim
    notify_closed_claim(item, item.claim_requested_by, item.updated_at.isoformat())


def dispose(actor, space_id, pk, *, note=""):
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        item = _locked(space, pk)
        _require_found(item)
        _require_claimant_scope(actor, item)
        item.status, item.disposed_at = LostFoundItem.Status.DISPOSED, timezone.now()
        item.disposal_note, item.resolved_by = (note or "")[:200], actor
        item.save(update_fields=["status", "disposed_at", "disposal_note", "resolved_by", "updated_at"])
        audit.record(actor, "lost_found.disposed", makerspace=space, target=item, meta={"item_id": item.pk})
        _tell_pending_claimant(item)
    return item


def decline_claim(actor, space_id, pk):
    """Staff turn a pending claim down; the item stays found and the next member may ask (REVIEW-984)."""
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        item = _locked(space, pk)
        _require_found(item)
        _require_claimant_scope(actor, item)
        if item.claim_requested_by_id is None:
            raise ValidationError({"detail": gettext("Nobody has asked for this item.")})
        claimant = item.claim_requested_by
        item.claim_requested_by, item.claim_requested_at, item.claim_note = None, None, ""
        item.save(update_fields=["claim_requested_by", "claim_requested_at", "claim_note", "updated_at"])
        audit.record(actor, "lost_found.claim_declined", makerspace=space, target=item,
                     meta={"item_id": item.pk})
        from .notifications_lost_found import notify_declined_claim
        notify_declined_claim(item, claimant, item.updated_at.isoformat())
    return item


def request_claim(user, space, pk, *, note=""):
    """A member says "this is mine". One open request per item; staff decide."""
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space.pk), transaction.atomic():
        space = require_module_locked(space.pk, "membership")
        require_board(space)
        from apps.makerspaces.member_activity_service import active_membership

        if active_membership(user, space.pk) is None:
            raise Http404
        item = _locked(space, pk)
        if item.status != LostFoundItem.Status.FOUND:
            raise Http404
        if item.claim_requested_by_id is not None and item.claim_requested_by_id != user.pk:
            raise ValidationError({"detail": gettext("Someone has already asked for this item; staff will follow up.")})
        item.claim_requested_by, item.claim_requested_at = user, timezone.now()
        item.claim_note = (note or "")[:200]
        item.save(update_fields=["claim_requested_by", "claim_requested_at", "claim_note", "updated_at"])
        audit.record(user, "lost_found.claim_requested", makerspace=space, target=item, meta={"item_id": item.pk})
    return item


def unclaimed_items(space):
    if not board_on(space):
        return LostFoundItem.objects.none()
    return LostFoundItem.objects.filter(makerspace=space, status=LostFoundItem.Status.FOUND)
