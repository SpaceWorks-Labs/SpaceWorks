"""R4 shard 02: event payout finance (`event_payouts.authority.authorize`: standing else 404, VIEW_FINANCE else 403;
record/amend add RECORD_REIMBURSEMENT_PAYOUT in `transactions.command(payout=True)`). The owner/member routes are not
staff operations."""
_FIN = (("all", ("view_finance",)),)
# 1290 sweep: preserve the finance gate's typed refusal in the committed payout matrix; backend/apps/payments/event_payouts/authority.py:32-39
_FIN_TYPED = _FIN + (("refusal_code", ("finance_required",)),)
_PAY = _FIN_TYPED + (("all", ("record_reimbursement_payout",)),)
_M = "apps.payments.event_payouts."

ROWS = (
    # 1290 sweep: require the exact code for standing staff without finance authority; backend/apps/payments/event_payouts/authority.py:31-37
    (_M + "views_finance", "FinancePayoutDetailView", "GET", _FIN_TYPED),
    (_M + "views_finance", "PayoutDashboardView", "GET", _FIN_TYPED),  # 1290 sweep: standing staff without finance get the typed HTTP 403; backend/apps/payments/event_payouts/authority.py:39-41
    # 1290 sweep: these views admit finance before reading or mutating a payout; backend/apps/payments/event_payouts/authority.py:32-39
    (_M + "views_finance", "DownloadExportView", "GET", _FIN_TYPED),
    (_M + "views_finance", "ExportPayoutView", "POST", _FIN_TYPED),
    (_M + "views_finance", "VerifyPayeeView", "POST", _FIN_TYPED),
    (_M + "views_finance", "CorrectPayeeView", "POST", _FIN_TYPED),
    (_M + "views_finance", "RevealPayeeView", "POST", _FIN_TYPED),
    (_M + "views_finance", "HoldPayoutView", "POST", _FIN_TYPED),  # 1290 sweep: keep the exact finance refusal code; backend/apps/payments/event_payouts/authority.py:39-41
    (_M + "views_finance", "ReleaseHoldView", "POST", _FIN_TYPED),  # 1290 sweep: finance before hold release; backend/apps/payments/event_payouts/authority.py:32-39
    (_M + "views_finance", "AcknowledgeEligibilityView", "POST", _FIN_TYPED),  # 1290 sweep: keep the exact finance refusal code; backend/apps/payments/event_payouts/authority.py:39-41
    (_M + "views_finance", "CancelPayoutView", "POST", _FIN_TYPED),  # 1290 sweep: keep the exact finance refusal code; backend/apps/payments/event_payouts/authority.py:39-41
    (_M + "views_finance", "RecordPayoutView", "POST", _PAY),
    (_M + "views_finance", "AmendPayoutView", "POST", _PAY),
    (_M + "views_files", "FinanceAttachmentDownloadView", "GET", _FIN_TYPED),  # 1290 sweep: finance authority precedes all byte access; backend/apps/payments/event_payouts/downloads.py:17-25 and authority.py:39-41
)
