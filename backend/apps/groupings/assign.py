"""Decision 960 (item 4): who holds which grouping value, and which values a staff member is confined to.

* `set_member_value(actor, membership, dimension_id, value_id)` -- give a community member a value in one dimension
  (None clears it). A scoped actor (unit or grouping) may only touch members in their own scope and only hand out
  values inside it (`grouping_scope_forbids`).
* `set_staff_scope(actor, staff_membership, value_ids)` -- confine a STAFF membership to values (empty lifts it).
  A space-wide act: a scoped caller is refused. Needs `membership.grouping_scoped_staff`.
* `record_request_values` / `apply_request_values` -- the join form's choices, stored on the request and copied to
  the membership on activation (never overwriting a value staff already set).

Audit meta carries ids only.
"""
from django.db import transaction
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.audit import services as audit
from apps.core.ascii_int import ascii_int
from apps.groupings import scope as grouping_scope
from apps.groupings.models import (
    GroupingDimension, GroupingValue, MembershipGroupingValue, RequestGroupingValue, StaffGroupingScope,
)
from apps.groupings.services import GroupingError, locked_space
from apps.makerspaces import member_unit_scope as unit_scope
from apps.makerspaces.membership_features import membership_feature_on, require_membership_feature_locked
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.whole_space_managers import refuse_limit


def _live_value(space, dimension_id, value_id):
    value = GroupingValue.objects.select_related("dimension").filter(
        makerspace=space, dimension_id=dimension_id, pk=value_id).first()
    if value is None or value.archived_at is not None or value.dimension.archived_at is not None:
        raise GroupingError("grouping_value_missing", gettext("Choose an active value of this dimension."))
    return value


def set_member_value(actor, membership, dimension_id, value_id, *, action=None, source="staff"):
    with transaction.atomic():
        space = locked_space(membership.makerspace_id)
        membership = MakerspaceMembership.all_tracks.select_for_update().get(pk=membership.pk, makerspace=space)
        unit_scope.require_member_in_scope(actor, membership, action)
        dimension = GroupingDimension.objects.filter(makerspace=space, pk=dimension_id).first()
        if dimension is None:
            raise GroupingError("grouping_dimension_missing", gettext("Choose a dimension of this makerspace."))
        rules = grouping_scope.rules_for(actor, space.pk, action) or {}
        current = MembershipGroupingValue.objects.filter(membership=membership, dimension=dimension).first()
        if value_id is None:
            if dimension.pk in rules:
                raise GroupingError("grouping_scope_forbids", gettext("You can only place members in your own scope."))
            if current is not None:
                current.delete()
                audit.record(actor, "membership.grouping_changed", makerspace=space, target=membership,
                             meta={"membership_id": membership.pk, "dimension_id": dimension.pk,
                                   "from_value_id": current.value_id, "to_value_id": None, "source": source})
            return None
        value = _live_value(space, dimension.pk, value_id)
        if not grouping_scope.value_in_scope(actor, space.pk, value, action):
            raise GroupingError("grouping_scope_forbids", gettext("You can only place members in your own scope."))
        if current is not None and current.value_id == value.pk:
            return current
        previous = current.value_id if current else None
        row = current or MembershipGroupingValue(makerspace=space, membership=membership, dimension=dimension)
        row.value = value
        row.save()
        audit.record(actor, "membership.grouping_changed", makerspace=space, target=membership,
                     meta={"membership_id": membership.pk, "dimension_id": dimension.pk, "from_value_id": previous,
                           "to_value_id": value.pk, "source": source})
        return row


def member_values(membership):
    """{dimension_id: GroupingValue} the member holds."""
    return {row.dimension_id: row.value for row in MembershipGroupingValue.objects.filter(
        membership=membership).select_related("value")}


def set_staff_scope(actor, staff_membership, value_ids):
    ids = sorted({int(value) for value in (value_ids or [])})
    with transaction.atomic():
        space = locked_space(staff_membership.makerspace_id)
        require_membership_feature_locked(space.pk, "grouping_scoped_staff")
        unit_scope.require_space_wide(actor, space.pk, rbac.Action.MANAGE_MEMBER_UNITS)
        staff = MakerspaceMembership.staff_tracks.select_for_update().filter(
            pk=staff_membership.pk, makerspace=space).first()
        if staff is None:
            raise GroupingError("staff_membership_required", gettext("Only a staff membership can be scoped."))
        values = {v.pk: v for v in GroupingValue.objects.select_related("dimension").filter(
            makerspace=space, pk__in=ids)}
        if set(values) != set(ids) or any(v.archived_at is not None or v.dimension.archived_at is not None or not v.path
                                          for v in values.values()):
            raise GroupingError("grouping_value_missing", gettext("Choose active values of this makerspace."))
        before = set(StaffGroupingScope.objects.filter(membership=staff).values_list("value_id", flat=True))
        if before == set(ids):
            return ids
        if ids:
            refuse_limit(staff)
        StaffGroupingScope.objects.filter(membership=staff).exclude(value_id__in=ids).delete()
        StaffGroupingScope.objects.bulk_create([
            StaffGroupingScope(makerspace=space, membership=staff, value_id=pk) for pk in ids if pk not in before])
        audit.record(actor, "staff.grouping_scope_changed", makerspace=space, target=staff,
                     meta={"membership_id": staff.pk, "value_ids": ids, "from_value_ids": sorted(before)})
        return ids


def staff_scope_ids(staff_membership):
    return sorted(StaffGroupingScope.objects.filter(membership=staff_membership).values_list("value_id", flat=True))


# -- the join form -----------------------------------------------------------------------------------------------

def join_dimensions(space):
    """Dimensions asked on the join form, with their live values. Empty while `membership.groupings` is off."""
    if not membership_feature_on(space, "groupings"):
        return []
    rows = GroupingDimension.objects.filter(makerspace=space, ask_on_join=True, archived_at__isnull=True)
    out = []
    for dimension in rows:
        values = GroupingValue.objects.filter(dimension=dimension, archived_at__isnull=True)
        out.append({"id": dimension.pk, "name": dimension.name, "kind": dimension.kind,
                    "required": dimension.required_on_join,
                    "values": [{"id": v.pk, "name": v.name, "parent_id": v.parent_id} for v in values]})
    return out


def clean_join_values(space, raw):
    """{dimension_id: GroupingValue} from the join payload `{"<dimension_id>": value_id}`; a 400 on any bad choice.

    Inert (None) while the switch is off, like the unit code. A required dimension must be answered."""
    if not membership_feature_on(space, "groupings"):
        return None
    raw = raw if isinstance(raw, dict) else {}
    chosen, errors = {}, {}
    asked = {d.pk: d for d in GroupingDimension.objects.filter(
        makerspace=space, ask_on_join=True, archived_at__isnull=True)}
    for key in raw:
        if ascii_int(key) not in asked:
            errors[str(key)] = gettext("This question is not asked.")
    for dimension in asked.values():
        value_id = raw.get(str(dimension.pk), raw.get(dimension.pk))
        if value_id in (None, ""):
            if dimension.required_on_join:
                errors[str(dimension.pk)] = gettext("This is required.")
            continue
        try:
            chosen[dimension.pk] = _live_value(space, dimension.pk, ascii_int(value_id))
        except (GroupingError, TypeError, ValueError):
            errors[str(dimension.pk)] = gettext("Choose one of the listed values.")
    if errors:
        from rest_framework.exceptions import ValidationError
        raise ValidationError({"grouping_values": errors})
    return chosen


def record_request_values(request, chosen):
    for dimension_id, value in (chosen or {}).items():
        RequestGroupingValue.objects.update_or_create(
            request=request, dimension_id=dimension_id,
            defaults={"makerspace": request.makerspace, "value": value})


def apply_request_values(membership, request, actor=None):
    """On activation: give the new member what their request chose; never overwrites a value already set."""
    if request is None or not membership_feature_on(membership.makerspace, "groupings"):
        return []
    applied = []
    for choice in RequestGroupingValue.objects.filter(request=request).select_related("value", "dimension"):
        if choice.value.archived_at is not None:
            continue
        row, created = MembershipGroupingValue.objects.get_or_create(
            membership=membership, dimension=choice.dimension,
            defaults={"makerspace": membership.makerspace, "value": choice.value})
        if created:
            applied.append(choice.dimension_id)
            audit.record(actor, "membership.grouping_changed", makerspace=membership.makerspace, target=membership,
                         meta={"membership_id": membership.pk, "dimension_id": choice.dimension_id,
                               "from_value_id": None, "to_value_id": choice.value_id, "source": "join"})
    return applied
