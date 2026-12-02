"""Global account profile (decisions 302-305): literal export classification.

`AccountProfile` and its three children are ACCOUNT-level data: they belong to the person, not to
any makerspace, so no tenant export or tenant dump carries them (a space only ever sees the
per-space directory projection, built at read time). They are omitted from the tenant dataset
registry and DROPPED by the tenant dump; they travel with the account (merge, purge) instead.

The one `accounts.User` FK (`AccountProfile.user`) is therefore an excluded edge, with this
reason, and the free-form JSON columns hold member-typed content, never user references.
"""

OMITTED_MODELS = {
    "makerspaces.AccountProfile": "Account-level profile; exported and purged with the account, never a space's data.",
    "makerspaces.AccountProject": "Child of the account-level profile; account-level, not tenant data.",
    "makerspaces.AccountTimelineEntry": "Child of the account-level profile; account-level, not tenant data.",
    "makerspaces.ProfileAchievement": "Child of the account-level profile; account-level, not tenant data.",
    "makerspaces.ProjectImage": "Gallery image of an account-level project; account-level, not tenant data.",
    "makerspaces.ProjectTeammate": "Teammate link of an account-level project; account-level, not tenant data.",
    "makerspaces.ProjectInvite": "Pending teammate invitation to an account-level project; account-level, not tenant data.",
    "makerspaces.TeammateBlock": "A person's block on an owner adding them to projects; account-level, not tenant data.",
    "accounts.AccountProfilePhoto": "Account-level private profile photo; exported and purged with the account, "
                                    "never a space's data (a card holds its own copy).",
}
EXCLUDED_USER_EDGE_REASONS = {
    ("makerspaces.AccountProfile", "user"): "Account-level profile; omitted from every tenant export and dump.",
    ("accounts.AccountProfilePhoto", "user"): "Account-level profile photo; omitted from every tenant export and dump.",
    ("makerspaces.ProjectTeammate", "user"): "Teammate of an account-level project; omitted from every tenant export and dump.",
    ("makerspaces.ProjectInvite", "user"): "Invitee of an account-level project; omitted from every tenant export and dump.",
    ("makerspaces.ProjectInvite", "invited_by"): "Who invited a teammate to an account-level project; omitted from every tenant export and dump.",
    ("makerspaces.TeammateBlock", "owner"): "Owner a person blocked from adding them to projects; omitted from every tenant export and dump.",
    ("makerspaces.TeammateBlock", "person"): "Person who blocked an owner from adding them to projects; omitted from every tenant export and dump.",
    ("makerspaces.ProjectTeammate", "added_by"): "Who added a teammate to an account-level project; omitted from every tenant export and dump.",
}
RELATIONAL_USER_FIELDS = frozenset(EXCLUDED_USER_EDGE_REASONS)
# The four models are OMITTED above, so none of their JSON fields is part of an export and the JSON-reference
# guard (which demands exact equality with the exported models' JSON fields) must not list them.
NON_REFERENCE_JSON_FIELDS = frozenset()
