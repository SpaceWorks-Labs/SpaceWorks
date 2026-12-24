"""Staff routes of `audit` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "audit.views_activity.ActivityListView": "person | permission",
    "audit.views_activity.ActivityPeopleView": "person | permission",
}
