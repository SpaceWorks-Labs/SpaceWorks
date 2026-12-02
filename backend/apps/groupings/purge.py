"""Decision 960: what a purge removes of the grouping tables.

Pointers first (member / request values, staff scopes), then values deepest first (a value PROTECTs its children's
`parent`), then dimensions and smart groups. Members, plans, staff roles and payments are never touched: scoped staff
simply become space-wide again because their scope rows go.
"""


def _querysets(makerspace):
    from apps.groupings.models import (
        GroupingDimension, GroupingValue, MembershipGroupingValue, RequestGroupingValue, SmartGroup,
        StaffGroupingScope,
    )
    for model in (MembershipGroupingValue, RequestGroupingValue, StaffGroupingScope, SmartGroup):
        yield model.objects.filter(makerspace=makerspace)
    for depth in range(5, 0, -1):
        for value in GroupingValue.objects.filter(makerspace=makerspace):
            if value.path.count("/") - 1 == depth:
                yield GroupingValue.objects.filter(pk=value.pk)
    yield GroupingDimension.objects.filter(makerspace=makerspace)


def module_delete(makerspace):
    from apps.makerspaces.module_purge_collectors_single_model import _delete
    labels, total = frozenset(), 0
    for queryset in _querysets(makerspace):
        count, model_labels = _delete(queryset)
        labels, total = labels | model_labels, total + count
    return total, labels


def preview(makerspace):
    from apps.groupings.models import (
        GroupingDimension, GroupingValue, MembershipGroupingValue, SmartGroup, StaffGroupingScope,
    )
    return {"grouping_dimensions": GroupingDimension.objects.filter(makerspace=makerspace).count(),
            "grouping_values": GroupingValue.objects.filter(makerspace=makerspace).count(),
            "member_grouping_values": MembershipGroupingValue.objects.filter(makerspace=makerspace).count(),
            "staff_grouping_scopes": StaffGroupingScope.objects.filter(makerspace=makerspace).count(),
            "smart_groups": SmartGroup.objects.filter(makerspace=makerspace).count()}
