"""Decision 960 (item 4): the member-list filters for groupings, used by `apply_member_filters` (the register, the
roster, "print cards for everyone matching", bulk actions). Both take an already tenant- and scope-narrowed queryset,
so they can only shrink it. An unknown id or a malformed value yields NO members (not everyone)."""
from django.db.models import Exists, OuterRef, Q

from apps.core.ascii_int import ascii_int
from apps.groupings.models import GroupingValue, MembershipGroupingValue, SmartGroup


def apply_grouping_filter(queryset, raw, space):
    if not raw:
        return queryset
    dimension_id, _, value_id = str(raw).partition(":")
    dimension_id, value_id = ascii_int(dimension_id), ascii_int(value_id)
    if dimension_id is None or value_id is None:
        return queryset.none()
    value = GroupingValue.objects.filter(makerspace=space, dimension_id=dimension_id, pk=value_id).first()
    if value is None or not value.path:  # a blank path would match every value of the dimension
        return queryset.none()
    held = MembershipGroupingValue.objects.filter(
        Q(value__path__startswith=value.path), membership=OuterRef("pk"), dimension_id=value.dimension_id)
    return queryset.filter(Exists(held))


def apply_smart_group_filter(queryset, raw, space):
    if not raw:
        return queryset
    group_id = ascii_int(raw)
    group = SmartGroup.objects.filter(makerspace=space, pk=group_id, archived_at__isnull=True).first() if group_id else None
    if group is None:
        return queryset.none()
    from apps.groupings.smart import smart_group_queryset
    return smart_group_queryset(group, space, base=queryset)
