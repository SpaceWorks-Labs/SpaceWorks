"""Staff routes of `event_reimbursements` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "event_reimbursements.views_admin.AttendanceAttestView.post": "money | unit",
    "event_reimbursements.views_admin.AwardDecisionView.post": "money | unit",
    "event_reimbursements.views_admin.ClaimDetailView.get": "money | unit",
    "event_reimbursements.views_admin.ClaimExtendView.post": "money | unit",
    "event_reimbursements.views_admin.ClaimListView.get": "money | unit",
    "event_reimbursements.views_admin.ClaimReviewView.post": "money | unit",
    "event_reimbursements.views_admin.CorrectDecisionView.post": "money | unit",
    "event_reimbursements.views_admin.CrewPoolView.post": "money | permission",
    "event_reimbursements.views_admin.DirectBookingCancelView.post": "money | unit",
    "event_reimbursements.views_admin.DirectBookingView.post": "money | unit",
    "event_reimbursements.views_admin.ProgrammeView.patch": "money | unit",
    "event_reimbursements.views_admin.ProgrammeView.post": "money | permission",
    "event_reimbursements.views_admin.ReceiptOverrideView.post": "money | unit",
    "event_reimbursements.views_admin.RequestListView.get": "money | unit",
    "event_reimbursements.views_admin.StaffClaimView.post": "money,person | unit",
}
