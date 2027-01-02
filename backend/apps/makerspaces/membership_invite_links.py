"""Shareable membership invite links: create, list, revoke, redeem (X11).

Staff with MANAGE_MEMBERS create a link (optional label, plan, use limit, expiry) and see
its clear code exactly once. Redeeming happens inside the join request's makerspace lock:
the link row is locked, checked (not revoked, not expired, uses left) and its use count
bumped in the same transaction as the request it admits, so a link can never be used
more times than its limit however many people click at once.
"""
from django.utils.translation import gettext
import hashlib
import hmac
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts import rbac
from apps.admin_api.permissions import require_action
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import MembershipInviteLink, MembershipPlan

MAX_USES = 10000


def code_digest(code):
    message = f"membership-invite:{str(code or '').strip()}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def create_link(actor, makerspace, *, label="", plan_id=None, max_uses=1, expires_at=None, unit_id=None,
                grouping_values=None):
    if not 1 <= int(max_uses) <= MAX_USES:
        raise ValidationError({"max_uses": gettext('Use a limit between 1 and {MAX_USES}.').format(MAX_USES=MAX_USES)})
    code = secrets.token_urlsafe(18)
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace.pk, "admission_tools")
        require_action(actor, rbac.Action.MANAGE_MEMBERS, makerspace.pk)
        if expires_at is not None and expires_at <= timezone.now():
            raise ValidationError({"expires_at": gettext("Choose a time in the future.")})
        _require_preset_scope(actor, makerspace, plan_id, unit_id, grouping_values)
        plan = None
        if plan_id is not None:
            plan = MembershipPlan.objects.filter(makerspace=makerspace, pk=plan_id, is_active=True,
                                                 archived_at__isnull=True).first()
            if plan is None:
                raise ValidationError({"plan_id": gettext("Choose an active plan in this makerspace.")})
        unit = None
        if unit_id is not None:  # parity O-B1: the link preselects a unit (`membership.units`)
            from apps.makerspaces.membership_features import membership_feature_on
            from apps.makerspaces.models_member_units import MemberUnit
            unit = MemberUnit.objects.filter(makerspace=makerspace, pk=unit_id, archived_at__isnull=True).first()
            if unit is None or not membership_feature_on(makerspace, "units"):
                raise ValidationError({"unit_id": gettext("Choose an active unit in this makerspace.")})
        presets = _clean_grouping_presets(makerspace, grouping_values)
        link = MembershipInviteLink.objects.create(
            makerspace=makerspace, code_digest=code_digest(code), label=(label or "")[:120], plan=plan, unit=unit,
            grouping_values=presets, max_uses=int(max_uses), expires_at=expires_at, created_by=actor,
        )
        audit.record(actor, "membership.invite_link_created", makerspace=makerspace, target=link,
                     meta={"link_id": link.pk, "plan_id": plan.pk if plan else None, "max_uses": link.max_uses,
                           "unit_id": unit.pk if unit else None,
                           "grouping_presets": len(presets)})  # a count, never ids (audit reference guard)
    return link, code


def _require_preset_scope(actor, makerspace, plan_id, unit_id, grouping_values):
    """A unit- or grouping-scoped staff member can mint links only inside their own scope (F-6)."""
    from django.http import Http404
    from apps.makerspaces import member_unit_scope as scope
    action = rbac.Action.MANAGE_MEMBERS
    if unit_id is not None:
        from apps.makerspaces.models_member_units import MemberUnit
        unit = MemberUnit.objects.filter(makerspace=makerspace, pk=unit_id).first()
        if unit is not None and not scope.unit_in_scope(actor, makerspace.pk, unit, action):
            raise Http404()
    # A link with no unit admits people anywhere in the space; a grouping-limited actor cannot preset values.
    from apps.groupings.scope import rules_for
    if unit_id is None or plan_id is not None or grouping_values or rules_for(actor, makerspace.pk, action):
        scope.require_space_wide(actor, makerspace.pk, action)


def _clean_grouping_presets(makerspace, raw):
    """`{"<dimension_id>": value_id}` for live values of this space (decision 975); a 400 on anything else."""
    if not raw:
        return {}
    from apps.groupings.models import GroupingValue
    from apps.makerspaces.membership_features import membership_feature_on
    if not membership_feature_on(makerspace, "groupings"):
        raise ValidationError({"grouping_values": gettext("Turn on membership groupings to preset a value.")})
    cleaned = {}
    for dimension_id, value_id in raw.items():
        value = GroupingValue.objects.select_related("dimension").filter(
            makerspace=makerspace, dimension_id=dimension_id, pk=value_id, archived_at__isnull=True,
            dimension__archived_at__isnull=True).first()
        if value is None:
            raise ValidationError({"grouping_values": gettext("Choose active values of this makerspace's dimensions.")})
        cleaned[str(value.dimension_id)] = value.pk
    return cleaned


def revoke_link(actor, link):
    with transaction.atomic():
        makerspace = require_membership_feature_locked(link.makerspace_id, "admission_tools")
        require_action(actor, rbac.Action.MANAGE_MEMBERS, makerspace.pk)
        link = MembershipInviteLink.objects.select_for_update().get(pk=link.pk, makerspace=makerspace)
        _require_preset_scope(actor, makerspace, link.plan_id, link.unit_id, link.grouping_values)
        if link.revoked_at is None:
            link.revoked_at = timezone.now()
            link.save(update_fields=["revoked_at"])
            audit.record(actor, "membership.invite_link_revoked", makerspace=link.makerspace, target=link,
                         meta={"link_id": link.pk, "uses": link.uses})
    return link


def peek(makerspace, code):
    """The live link for `code` without consuming it (the join page shows its plan)."""
    link = MembershipInviteLink.objects.select_related("plan").filter(
        makerspace=makerspace, code_digest=code_digest(code)).first()
    if link is None or not link.live(timezone.now()):
        raise NotFound(gettext("This invite link is not valid."))
    return link


def redeem_locked(makerspace, code, *, actor):
    """Consume one use inside the join transaction."""
    lock_makerspaces((makerspace.pk,), role="write")
    link = MembershipInviteLink.objects.select_for_update().filter(
        makerspace=makerspace, code_digest=code_digest(code)).first()
    if link is None or not link.live(timezone.now()):
        raise NotFound(gettext("This invite link is not valid."))
    link.uses += 1
    link.save(update_fields=["uses"])
    audit.record(actor, "membership.invite_link_redeemed", makerspace=makerspace, target=link,
                 meta={"link_id": link.pk, "uses": link.uses})
    return link
