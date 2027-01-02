"""Staff routes of `audit` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "audit.views_activity.ActivityListView": "person | permission",
    "audit.views_activity.ActivityPeopleView": "person | permission",
    "audit.views_verification.AuditVerificationListCreateView.post": ("money | permission",
        'Returns the run only, no entries. Narrowing it to one person or target needs a full browser session (2474).'),
}
