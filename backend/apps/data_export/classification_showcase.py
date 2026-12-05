"""Decisions 978-982 (skills and projects showcase): literal export classification.

`ShowcaseHide` is the only tenant-scoped model: a staff mark that hides one member's skill (through their
membership) or one project from THIS space's directory and gallery. It travels with the space; `project_id` is a
bare integer naming an account-level row (never remapped: a hide whose project is absent matches nothing), and the
only `accounts.User` FK is `hidden_by` (SET_NULL, authorship only). `ProjectImage` and `ProjectTeammate` belong to the
account-level profile and are omitted in `classification_account_profile`.
"""
from .types import TenantPredicate as P

FIELDS = {
    "makerspaces.ShowcaseHide": "id makerspace kind membership skill_key project_id reason hidden_by created_at",
}
DATASETS = {
    "makerspaces.ShowcaseHide": ("members/showcase_hides.csv", P(("makerspace",))),
}
RELATIONAL_USER_FIELDS = frozenset({("makerspaces.ShowcaseHide", "hidden_by")})
