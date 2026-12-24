"""Staff routes of `organizations` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "organizations.views_admin.OrganizationDetailView.delete": "file | permission",
    "organizations.views_admin.OrganizationDetailView.get": "person | permission",
    "organizations.views_admin.OrganizationDetailView.patch": "person | permission",
    "organizations.views_admin.OrganizationInvitationListCreateView.get": "person | permission",
    "organizations.views_admin.OrganizationInvitationListCreateView.post": "money,person | permission",
    "organizations.views_admin.OrganizationListView.post": "person | permission",
    "organizations.views_admin.OrganizationMembershipListView.get": "person | permission",
    "organizations.views_governance.OrganizationMembershipDetailView.patch": "money,person | permission",
    "organizations.views_review.OrganizationResubmitView.post": "person | permission",
    "organizations.views_review.OrganizationReviewQueueView.get": "person | permission",
    "organizations.views_self_service.OrganizationSelfServiceView.get": "person | permission",
    "organizations.views_self_service.OrganizationSelfServiceView.post": "person | permission",
}
