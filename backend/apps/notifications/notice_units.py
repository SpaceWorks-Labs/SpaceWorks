"""Which unit a notice belongs to, who may edit it and who reads it (decision 2242).

A notice with no unit speaks for the whole space: only whole-space staff post, edit or remove it. Staff limited to
one unit post to their unit; that notice reaches the unit's members (sub-units included) and never the public page.
A unit's notice stays with the unit when unit limits are switched off, so a switch never widens who reads it.

* Limited staff see whole-space notices, their unit's and those of the units above it (all of which their members
  read); another unit's notice answers 404 like a missing one. Only their unit's own notices are editable.
* A role also limited to grouping values reaches part of its unit, and a notice cannot be addressed to a grouping:
  it reads the same notices and posts or edits none.
"""
from django.db.models import BooleanField, Case, Prefetch, Q, Value, When
from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import (
    is_narrowed, limited_by_grouping, narrow_user_queryset, require_space_wide, unit_paths_for,
)
from apps.makerspaces.models import MembershipUnit, MemberUnit

from .models_notices import SpaceNotice, SpaceNoticeDismissal

MANAGE = rbac.Action.MANAGE_MEMBERS


def _with_ancestors(paths):
    """"/A/B/" -> "/A/" and "/A/B/": the units whose notices reach someone standing in these paths."""
    found = set()
    for path in paths:
        parts = [part for part in path.split("/") if part]
        found |= {"/" + "/".join(parts[:end]) + "/" for end in range(1, len(parts) + 1)}
    return sorted(found)


def _own_q(paths):
    query = Q(pk__in=[])
    for path in paths:
        query |= Q(unit__path__startswith=path)
    return query


def staff_rows(actor, space):
    """The notices this staff member may see, each with `can_edit` and the dismissals of members they may see."""
    rows = SpaceNotice.objects.filter(makerspace=space).select_related("created_by", "unit")
    dismissals = SpaceNoticeDismissal.objects.filter(makerspace=space)
    if is_narrowed(actor, space.pk, MANAGE):
        paths = unit_paths_for(actor, space.pk, MANAGE) or []
        own = _own_q(paths)
        editable = Value(not limited_by_grouping(actor, space.pk, MANAGE))
        rows = rows.filter(Q(unit__isnull=True) | Q(unit__path__in=_with_ancestors(paths)) | own).annotate(
            can_edit=Case(When(own, then=editable), default=Value(False), output_field=BooleanField()))
        dismissals = narrow_user_queryset(dismissals, actor, space.pk, "user_id", MANAGE)
    return rows.prefetch_related(Prefetch("dismissals", queryset=dismissals))


def require_editable(actor, space, notice):
    """404 for another unit's notice, 403 `unit_scope_forbids` for one that speaks for more than the actor's unit."""
    if not is_narrowed(actor, space.pk, MANAGE):
        return
    row = staff_rows(actor, space).filter(pk=notice.pk).first()
    if row is None:
        raise Http404
    if not row.can_edit:
        require_space_wide(actor, space.pk, MANAGE)


def may_announce(actor, space, notice):
    """May the sweep still send this notice in the poster's name (active, manages members, not since limited)?"""
    if actor is None or not actor.is_active or not rbac.can(actor, MANAGE, space.pk):
        return False
    return not is_narrowed(actor, space.pk, MANAGE) or staff_rows(actor, space).filter(
        pk=notice.pk, can_edit=True).exists()


def for_post(actor, space, unit_id, audience):
    """The unit a new notice belongs to: None (the whole space) or a unit the actor may post to."""
    units = MemberUnit.objects.filter(makerspace=space, archived_at__isnull=True)
    if is_narrowed(actor, space.pk, MANAGE):
        paths = unit_paths_for(actor, space.pk, MANAGE)
        if not paths or audience == SpaceNotice.Audience.PUBLIC or limited_by_grouping(actor, space.pk, MANAGE):
            require_space_wide(actor, space.pk, MANAGE)
        if unit_id is None:
            own = list(units.filter(path__in=paths)[:2])
            if len(own) != 1:
                raise ValidationError({"unit": gettext("Choose the unit this notice is for.")})
            return own[0]
        reach = Q(pk__in=[])
        for path in paths:
            reach |= Q(path__startswith=path)
        units = units.filter(reach)
    if unit_id is None:
        return None
    unit = units.filter(pk=unit_id).first()
    if unit is None:
        raise ValidationError({"unit": gettext("Choose an active unit in this space.")})
    if audience == SpaceNotice.Audience.PUBLIC:
        raise ValidationError({"audience": gettext("A unit's notice is for its members only.")})
    return unit


def check_audience(notice, audience):
    if notice.unit_id is not None and audience == SpaceNotice.Audience.PUBLIC:
        raise ValidationError({"audience": gettext("A unit's notice is for its members only.")})


def for_reader(rows, user, space):
    """Whole-space notices plus those of the reader's own unit and the units above it."""
    paths = MembershipUnit.objects.filter(makerspace=space, membership__user=user,
                                          membership__status="active").values_list("unit__path", flat=True)
    return rows.filter(Q(unit__isnull=True) | Q(unit__path__in=_with_ancestors(paths)))


def recipients(members, notice):
    """The members an announcement reaches."""
    if notice.unit_id is None:
        return members
    return members.filter(unit_assignment__unit__path__startswith=notice.unit.path)
