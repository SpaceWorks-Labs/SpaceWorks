"""Staff routes of `hosting_requests` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "hosting_requests.views_staff.MakerspaceHostingInvitationCancelView.post": "person | permission",
    "hosting_requests.views_staff.MakerspaceHostingInvitationsView.post": "person | permission",
    "hosting_requests.views_staff.OrganizationHostingInvitationCancelView.post": "person | permission",
    "hosting_requests.views_staff.OrganizationHostingInvitationsView.post": "person | permission",
}
