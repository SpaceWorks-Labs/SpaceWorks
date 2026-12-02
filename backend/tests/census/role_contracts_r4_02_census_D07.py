"""R4 shard 02: event payout finance (`event_payouts.authority.authorize`: standing else 404, VIEW_FINANCE else 403;
record/amend add RECORD_REIMBURSEMENT_PAYOUT in `transactions.command(payout=True)`). The owner/member routes are not
staff operations."""
_FIN = (("all", ("view_finance",)),)
_PAY = _FIN + (("all", ("record_reimbursement_payout",)),)
_M = "apps.payments.event_payouts."

ROWS = (
    (_M + "views_finance", "FinancePayoutDetailView", "GET", _FIN),
    (_M + "views_finance", "PayoutDashboardView", "GET", _FIN),
    (_M + "views_finance", "DownloadExportView", "GET", _FIN),
    (_M + "views_finance", "ExportPayoutView", "POST", _FIN),
    (_M + "views_finance", "VerifyPayeeView", "POST", _FIN),
    (_M + "views_finance", "CorrectPayeeView", "POST", _FIN),
    (_M + "views_finance", "RevealPayeeView", "POST", _FIN),
    (_M + "views_finance", "HoldPayoutView", "POST", _FIN),
    (_M + "views_finance", "ReleaseHoldView", "POST", _FIN),
    (_M + "views_finance", "AcknowledgeEligibilityView", "POST", _FIN),
    (_M + "views_finance", "CancelPayoutView", "POST", _FIN),
    (_M + "views_finance", "RecordPayoutView", "POST", _PAY),
    (_M + "views_finance", "AmendPayoutView", "POST", _PAY),
    (_M + "views_files", "FinanceAttachmentDownloadView", "GET", _FIN),
)
