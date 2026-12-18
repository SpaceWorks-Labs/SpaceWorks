"""R12 shard 04 (D07-CLASSIFY, chunk 4: operations, organizations, payments, procurement, shop, warranty).

Only the rows whose authority is a CONSTANT of the handler (not of the fixture subject) are written; the rest of the chunk
stays a named gap (see the lane report). Rows, with the code they were read from:

* `payments/views_ledger.ReceiptUploadView.post`: `l5_gates.finance_space` = `finance_scope.finance_view(...).any` (403 with
  standing and no finance area, after the `finance.ledger` switch; 404 without standing), then
  `view.record_everything or view.record_domains`. For every catalogue role that is exactly "holds one finance area":
  `view_finance` (the Space Manager records through `record_payment`) or an area action. The areas are the same set as the
  sibling `LedgerEntryListView.get` row (r5_b_01 `_FIN`), so the clause is `any(_FIN)`. The Space Manager control records
  `can(VIEW_FINANCE)` (passing) inside `finance_view`.
* `payments/views_refund_cases.RefundCaseListView.get`: `refund_case_access.require_queue` -> `may_read_queue` = `can(VIEW_FINANCE)`
  or `can(action)` for any value of `reconciliation_authority.SUBJECT_ACTIONS`; none of them is `deny_local` (403 for staff
  standing, 404 for a stranger). `visible_cases` then only narrows the page (an empty page is still 200).
* `payments/donations/views_staff_area.ReceiptReissueView.post`: `gift_or_404(record=True)` = `staff_space` (`read_action` ANY of
  manage_donations / view_finance) then `may_record` (ANY of manage_donations / record_payment): the same two clauses the
  derived `DonationActionView.post` row carries (`donations/gates.py:123-139`).
"""
_FIN = ("view_finance", "edit_inventory", "manage_machines", "manage_bookings", "manage_events", "manage_shop",
        "manage_donations")  # finance_scope.finance_view: view_finance plus every DOMAIN_ACTIONS value
_REFUND_CASE = ("view_finance", "manage_machines", "manage_bookings", "manage_events", "manage_makerspace",
                "manage_members", "issue_request", "return_request", "manage_donations", "manage_shop")
# may_read_queue: view_finance + set(SUBJECT_ACTIONS.values())

ROWS = (
    ("apps.payments.views_ledger", "ReceiptUploadView", "POST", (("any", _FIN),)),
    ("apps.payments.views_refund_cases", "RefundCaseListView", "GET", (("any", _REFUND_CASE),)),
    ("apps.payments.donations.views_staff_area", "ReceiptReissueView", "POST",
     (("any", ("manage_donations", "record_payment")), ("any", ("manage_donations", "view_finance")))),
)
