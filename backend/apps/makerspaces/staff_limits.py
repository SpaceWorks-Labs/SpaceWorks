"""Decision 2240: staff limited to a unit (or to grouping values) never hand out more access than they hold.

A unit limit is not an RBAC action (`member_unit_scope`), so role checks alone let a limited Space Manager
create a staff row without a limit, a second account of their own included. One rule closes that:

* a staff row a limited actor creates gets the actor's own limits (`limits_for_new_staff`, `apply_limits`);
* a staff row, or an invitation, whose limits are not inside the actor's does not exist for them
  (`narrow_staff_rows`, `narrow_invitations`), like a row of another space.

Whole-space staff, organization-derived managers and the superadmin are never limited (`rules_for` is None).
"""
from django.db.models import Q
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.audit import services as audit
from apps.groupings import scope as grouping_scope
from apps.groupings.models import GroupingValue, StaffGroupingScope
from apps.makerspaces.member_unit_scope import allowed_user_ids, unit_paths_for
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, StaffUnitScope

ACTION = rbac.Action.MANAGE_MAKERSPACE


def rules_for(actor, space_id, action=ACTION):
    """None = not limited; otherwise (unit path prefixes or None, {dimension id: path prefixes})."""
    units = unit_paths_for(actor, space_id, action)
    groupings = grouping_scope.rules_for(actor, space_id, action)
    return None if units is None and groupings is None else (units, groupings or {})


def is_limited(actor, space_id, action=ACTION):
    return rules_for(actor, space_id, action) is not None


def _under(path, prefixes):
    return bool(path) and any(prefix and path.startswith(prefix) for prefix in prefixes)


def _inside(rules, unit_path, values):
    """Whether limits (a unit path and {dimension id: [value paths]}) stay inside `rules`; no limit never does."""
    units, groupings = rules
    if units is not None and not _under(unit_path, units):
        return False
    return all(values.get(dimension) and all(_under(path, prefixes) for path in values[dimension])
               for dimension, prefixes in groupings.items())


def _by_dimension(values):
    result = {}
    for value in values:
        result.setdefault(value.dimension_id, []).append(value.path)
    return result


def narrow_staff_rows(queryset, actor, space_id, action=ACTION):
    """The staff rows of one space that a limited actor may see and change; untouched for everyone else."""
    rules = rules_for(actor, space_id, action)
    if rules is None:
        return queryset
    units = dict(StaffUnitScope.objects.filter(makerspace_id=space_id).values_list("membership_id", "unit__path"))
    values = {}
    for row in StaffGroupingScope.objects.filter(makerspace_id=space_id).select_related("value"):
        values.setdefault(row.membership_id, []).append(row.value)
    allowed = [pk for pk in units.keys() | values.keys()
               if _inside(rules, units.get(pk, ""), _by_dimension(values.get(pk, ())))]
    return queryset.filter(pk__in=allowed)


def staff_row_in_scope(actor, row, action=ACTION):
    return narrow_staff_rows(MakerspaceMembership.staff_tracks.filter(pk=row.pk), actor, row.makerspace_id,
                             action).exists()


def visible_user_ids(actor, space_id, action=ACTION):
    """None = everyone; otherwise the members and the staff of a limited actor's own unit, for people pickers."""
    if not is_limited(actor, space_id, action):
        return None
    staff = narrow_staff_rows(MakerspaceMembership.staff_tracks.filter(makerspace_id=space_id), actor, space_id, action)
    return allowed_user_ids(actor, space_id, action) | set(staff.values_list("user_id", flat=True))


def unit_staff_since(actor, space_id, action=ACTION):
    """None = the whole space; otherwise {user id: when the limit was set} for the limited staff of the actor's unit.

    This says which unit a thing belongs to, so unlike `visible_user_ids` a member of the unit does not count:
    whole-space staff may be one too, and what they add belongs to every unit.
    """
    if not is_limited(actor, space_id, action):
        return None
    staff = dict(narrow_staff_rows(MakerspaceMembership.staff_tracks.filter(makerspace_id=space_id), actor, space_id,
                                   action).values_list("pk", "user_id"))
    since = {}
    for scope in (StaffUnitScope, StaffGroupingScope):
        for pk, at in scope.objects.filter(membership_id__in=staff).values_list("membership_id", "updated_at"):
            since[staff[pk]] = max(at, since.get(staff[pk], at))
    return since


def added_by_unit(people, thing):
    """Whether one of `people` (`unit_staff_since`) added `thing` after their limit was set; before it they were not limited."""
    since = people.get(thing.created_by_id)
    return since is not None and thing.created_at >= since


def narrow_staff_across_spaces(queryset, actor, space_ids):
    """`narrow_staff_rows` for a list over several spaces: only the spaces that limit the actor are narrowed."""
    limited = [space_id for space_id in space_ids if is_limited(actor, space_id)]
    allowed = [pk for space_id in limited for pk in narrow_staff_rows(
        MakerspaceMembership.staff_tracks.filter(makerspace_id=space_id), actor, space_id).values_list("pk", flat=True)]
    return queryset.filter(~Q(makerspace_id__in=limited) | Q(pk__in=allowed)) if limited else queryset


def _resolve(space_id, limits):
    """(unit, values) a stored snapshot names, or None when one of them is gone."""
    unit_id, value_ids = limits.get("unit_id"), set(limits.get("grouping_value_ids") or ())
    unit = MemberUnit.objects.filter(makerspace_id=space_id, pk=unit_id).first() if unit_id else None
    values = list(GroupingValue.objects.filter(makerspace_id=space_id, pk__in=value_ids)) if value_ids else []
    return None if (unit_id and unit is None) or len(values) != len(value_ids) else (unit, values)


def _snapshot_inside(rules, space_id, limits):
    found = _resolve(space_id, limits or {})
    return found is not None and _inside(rules, found[0].path if found[0] else "", _by_dimension(found[1]))


def narrow_invitations(queryset, actor, space_id):
    """Invitations of one space whose stored limits stay inside a limited actor's own."""
    rules = rules_for(actor, space_id)
    if rules is None:
        return queryset
    known, allowed = {}, []
    for pk, limits in queryset.exclude(limits_snapshot={}).order_by().values_list("pk", "limits_snapshot"):
        key = repr(sorted(limits.items()))
        if key not in known:
            known[key] = _snapshot_inside(rules, space_id, limits)
        if known[key]:
            allowed.append(pk)
    return queryset.filter(pk__in=allowed)


def limits_of(actor, space_id):
    """The actor's own limits as a snapshot ({} = the whole space)."""
    rules = rules_for(actor, space_id)
    if rules is None:
        return {}
    own = {"makerspace_id": space_id, "membership__user": actor, "membership__status": "active"}
    unit_id = StaffUnitScope.objects.filter(**own).values_list("unit_id", flat=True).first()
    values = StaffGroupingScope.objects.filter(**own).values_list("value_id", flat=True)
    return {"unit_id": unit_id if rules[0] is not None else None,
            "grouping_value_ids": sorted(values) if rules[1] else []}


def limits_for_new_staff(actor, space_id, snapshot=None):
    """The limits a new staff row must carry: the actor's own, or an invitation's when it is still theirs to give."""
    if snapshot is None:
        return limits_of(actor, space_id)
    rules = rules_for(actor, space_id)
    if _resolve(space_id, snapshot) is None or (rules is not None and not _snapshot_inside(rules, space_id, snapshot)):
        # The inviter was limited, or the unit removed, after the invitation left: the link stops working.
        raise invitation_too_wide()
    return snapshot


def invitation_too_wide():
    """The typed refusal for an invitation whose sender could not send it today."""
    error = PermissionDenied()
    error.detail = {"code": "unit_scope_forbids",
                    "detail": gettext("This invitation gives more access than the person who sent it has now. "
                                      "Ask for a new invitation.")}
    return error


def apply_limits(actor, membership, limits):
    """Write `limits` on a staff row created in this transaction, audited like a limit set by hand."""
    unit_id, value_ids = limits.get("unit_id"), sorted(limits.get("grouping_value_ids") or ())
    space = membership.makerspace
    if unit_id:
        StaffUnitScope.objects.create(makerspace=space, membership=membership, unit_id=unit_id)
        audit.record(actor, "staff.unit_scope_changed", makerspace=space, target=membership,
                     meta={"membership_id": membership.pk, "from_unit_id": None, "to_unit_id": unit_id})
    if value_ids:
        StaffGroupingScope.objects.bulk_create([
            StaffGroupingScope(makerspace=space, membership=membership, value_id=pk) for pk in value_ids])
        audit.record(actor, "staff.grouping_scope_changed", makerspace=space, target=membership,
                     meta={"membership_id": membership.pk, "value_ids": value_ids, "from_value_ids": []})


def limit_names(actor, space_id):
    """The names of the unit and values the actor is limited to, for the console ([] = the whole space)."""
    found = _resolve(space_id, limits_of(actor, space_id))
    if found is None:
        return []
    unit, values = found
    return ([unit.name] if unit else []) + sorted(value.name for value in values)
