"""Decision 960 (groupings): literal export classification.

Dimensions, values, a member's / applicant's values, staff grouping scopes and smart groups are the space's own
organisation of its members and travel with it. A value's `path` is built from SLUGS (unique per dimension), so it
needs no remapping. Rows reference `MakerspaceMembership` / `MembershipRequest` (the person is the data subject
through that row). The only `accounts.User` FK is `SmartGroup.created_by` (SET_NULL, authorship only).
"""
from .types import TenantPredicate as P

FIELDS = {
    "groupings.GroupingDimension": "id makerspace name slug kind ask_on_join required_on_join sort_order archived_at "
                                   "created_at updated_at",
    "groupings.GroupingValue": "id makerspace dimension parent name slug path sort_order archived_at created_at "
                               "updated_at",
    "groupings.MembershipGroupingValue": "id makerspace membership dimension value assigned_at",
    "groupings.RequestGroupingValue": "id makerspace request dimension value",
    "groupings.StaffGroupingScope": "id makerspace membership value updated_at",
    "groupings.SmartGroup": "id makerspace name description definition created_by archived_at created_at updated_at",
    "groupings.EligibilityPolicy": "id makerspace area item_key rule created_at updated_at",
}
DATASETS = {
    "groupings.GroupingDimension": ("members/grouping_dimensions.csv", P(("makerspace",))),
    "groupings.GroupingValue": ("members/grouping_values.csv", P(("makerspace",))),
    "groupings.MembershipGroupingValue": ("members/membership_grouping_values.csv", P(("makerspace",))),
    "groupings.RequestGroupingValue": ("members/request_grouping_values.csv", P(("makerspace",))),
    "groupings.StaffGroupingScope": ("members/staff_grouping_scopes.csv", P(("makerspace",))),
    "groupings.SmartGroup": ("members/smart_groups.csv", P(("makerspace",))),
    "groupings.EligibilityPolicy": ("members/eligibility_policies.csv", P(("makerspace",))),
}
# The condition tree holds ids of plans, units, dimensions and values, remapped by the tenant projection like any
# other id; it carries no personal data (answer comparisons are short strings the space itself typed).
NON_REFERENCE_JSON_FIELDS = frozenset({("groupings.SmartGroup", "definition"), ("groupings.EligibilityPolicy", "rule")})
# Authorship of a saved filter: the only accounts.User edge (SET_NULL, never a data subject).
RELATIONAL_USER_FIELDS = frozenset({("groupings.SmartGroup", "created_by")})
