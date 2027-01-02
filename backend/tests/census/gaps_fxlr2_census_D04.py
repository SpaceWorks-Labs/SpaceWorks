"""D04 rows for time operations added by persona-fx-lending (round 1) and classified in persona-fx-lending-r2 F10."""

GAPS = {
    'apps/hardware_requests/loan_eligibility.py::require_no_overdue_block': ('d8365606d1760180f350ec2a7f9ec204ca7629493c3dedf735bc523ceb0a9a7b', 'CENSUS-D04-PROOF-176610', 'No executable DST/month/year boundary adapter; signals: call:now, call:timedelta, name, query:due_at__lte, query:return_due_at__lte. Elapsed-day cutoff (now - N days) on aware instants (decision 2130); test_overdue_block_fx_lending covers 14 and 15 days.'),
    'apps/hardware_requests/loan_reminders.py::reminder_line': ('186fb01f35bad6cf5f62faeb6f418f17873df035b12432d5c38c8064844c9141', 'CENSUS-D04-PROOF-176611', 'No executable DST/month/year boundary adapter; signals: name, temporal-comparison. Compares two aware instants and formats the due date in the borrower locale; no calendar arithmetic.'),
    'apps/hardware_requests/lost_workflow.py::declare_lost': ('3e7e1e855d8852a499c8b123f6974d222a33c9acd36c94e0de31f6b4294e1696', 'CENSUS-D04-PROOF-176612', 'No executable DST/month/year boundary adapter; signals: call:now. Stamps the lost units with the aware clock only; test_declare_lost_fx_lending covers the transition.'),
    'apps/hardware_requests/manual_reminders.py::send_manual_reminders': ('e64123dc76451b9a3ef47300e714e2f485c9145dcfc28561908401c0c78b4faa', 'CENSUS-D04-PROOF-176613', 'No executable DST/month/year boundary adapter; signals: call:now, name. Elapsed 24 h throttle window on aware instants (decision 2131); test_manual_reminders_fx_lending covers it.'),
}
