"""Staff routes of `accounts` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "accounts.views_mfa_reset.StaffMfaResetView.post": "person | unit",
    "accounts.views_staff_invitations.StaffInvitationListView.get": "person | unit,window",
    "accounts.views_staff_invitations.StaffInvitationResendView.get": "person | unit,window",
    "accounts.views_staff_invitations.StaffInvitationResendView.post": "person | unit,window",
    "accounts.views_staff_invitations.StaffInvitationRevokeView.get": "person | unit,window",
    "accounts.views_staff_invitations.StaffInvitationRevokeView.post": "person | unit,window",
}
