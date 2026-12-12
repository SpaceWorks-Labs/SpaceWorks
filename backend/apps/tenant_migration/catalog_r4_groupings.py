"""Decision 960 (groupings): tenant-dump field snapshot, authority and uniqueness.

Everything travels with the space (data_export `classification_r4_groupings`). A staff grouping scope only narrows
what the target's own role already grants and is inert while the target's `membership.grouping_scoped_staff` switch is
off. Dimension and value slugs and smart-group names are unique per space (or dimension); the parent-scoped keys are
declared in `unique_rules`.
"""
from apps.data_export.classification_r4_groupings import FIELDS as _FIELDS

FIELD_NAMES = {label: frozenset(names.split()) for label, names in _FIELDS.items()}
PROJECTED_LABELS = frozenset(FIELD_NAMES)


def authority_entries(authority, disposition):
    keep = disposition.PRESERVE

    def same(label, names, reason):
        return tuple(((label, name), authority(keep, reason)) for name in names.split())

    return (
        *same("groupings.GroupingDimension", "name slug kind ask_on_join required_on_join sort_order archived_at",
              "Dimensions are the space's own organisation of its members."),
        *same("groupings.GroupingValue", "name slug path sort_order archived_at",
              "Values and their slug paths are the space's own organisation of its members."),
        *same("groupings.SmartGroup", "name description definition archived_at",
              "A saved condition tree; it sends nothing."),
        *same("groupings.EligibilityPolicy", "area item_key rule",
              "Who-can-use rules are the space's own configuration; they send nothing."),
    )


def unique_rules(remap, policy):
    """Each key is unique per remapped parent row (dimension, membership or application), so it follows that parent.

    The guard only treats a dataset's own makerspace column as the tenant root, so these parent-scoped keys are
    declared rather than assumed.
    """
    reason = "Unique per remapped parent row; follows the imported parent."
    return {
        ("groupings.GroupingValue", "uniq_grouping_value_slug"): policy(remap, reason),
        ("groupings.MembershipGroupingValue", "uniq_member_grouping_dim"): policy(remap, reason),
        ("groupings.RequestGroupingValue", "uniq_request_grouping_dim"): policy(remap, reason),
        ("groupings.StaffGroupingScope", "uniq_staff_grouping_value"): policy(remap, reason),
        # Release-2 membership pause and space-notice dismissal: one live row per remapped membership / notice.
        ("makerspaces.MembershipFreeze", "membership_freeze_one_active"): policy(remap, reason),
        ("notifications.SpaceNoticeDismissal", "space_notice_dismissal_once"): policy(remap, reason),
    }
