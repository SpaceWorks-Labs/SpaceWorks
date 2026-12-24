"""Staff routes of `presence` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "presence.views_anthias.AnthiasPlayerDetailView.patch": "person | permission",
    "presence.views_anthias.AnthiasPlayerSyncView.post": "person | permission",
    "presence.views_anthias.AnthiasPlayersView.get": "person | permission",
    "presence.views_anthias.AnthiasPlayersView.post": "person | permission",
    "presence.views_display_admin.DisplayListClaimView.post": "money | permission",
    "presence.views_staff.PresenceRosterView.get": "person | unit",
    "presence.views_staff_guests.StaffCheckInGuestSearchView.get": "money,person | unit",
    "presence.views_staff_related.PresenceRelatedView.get": "person | unit",
}
