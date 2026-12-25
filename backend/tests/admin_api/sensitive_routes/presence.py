"""Staff routes of `presence` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "presence.views_anthias.AnthiasPlayerDetailView.patch": ("person | unit",
        "Players show the whole space's screens: staff limited to one unit are refused. Passwords are never returned."),
    "presence.views_anthias.AnthiasPlayerSyncView.post": ("person | unit",
        "Players show the whole space's screens: staff limited to one unit are refused. Passwords are never returned."),
    "presence.views_anthias.AnthiasPlayersView.get": ("person | unit",
        "Reading stays open to everyone who manages the space; the unit check here is only for changes. The user name is the player's own login, and the password is never returned."),
    "presence.views_anthias.AnthiasPlayersView.post": ("person | unit",
        "Players show the whole space's screens: staff limited to one unit are refused. Passwords are never returned."),
    "presence.views_display_admin.DisplayListClaimView.post": ("money | unit",
        'A screen shows the whole space: a unit-limited member of staff is refused.'),
    "presence.views_staff.PresenceRosterView.get": "person | unit",
    "presence.views_staff.StaffPresenceEndView.post": ("person | unit",
        'Nobody outside the unit can be checked out (404).'),
    "presence.views_staff.StaffPresenceStartView.post": ("person | unit",
        'Nobody outside the unit can be checked in (404).'),
    "presence.views_staff_guests.StaffCheckInGuestSearchView.get": "money,person | unit",
    "presence.views_staff_related.PresenceRelatedView.get": "person | unit",
}
