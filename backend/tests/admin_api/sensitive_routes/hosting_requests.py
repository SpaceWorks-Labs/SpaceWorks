"""Staff routes of `hosting_requests` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "hosting_requests.views_staff.MakerspaceHostingInvitationCancelView.post": ("person | unit",
        'A whole-space surface: a unit-limited member of staff is refused.'),
    "hosting_requests.views_staff.MakerspaceHostingInvitationsView.post": ("person | unit",
        'A whole-space surface: a unit-limited member of staff is refused.'),
    "hosting_requests.views_staff.OrganizationHostingInvitationCancelView.post": ("person | unit",
        'The right comes from the organization, which has no units. The unit check belongs to the space branch of the shared code and does not run here; the invitation must be of this organization.'),
    "hosting_requests.views_staff.OrganizationHostingInvitationsView.post": ("person | unit",
        'The right comes from the organization, which has no units. The unit check belongs to the space branch of the shared code and does not run here; the invitation must be of this organization.'),
}
