"""The words for why an accepted request cannot be issued, shared by the gates and the API schema."""

ISSUE_BLOCK_REASONS = (
    "deposit_due", "guest_pass", "membership_required", "membership_paused", "term_lapsed", "waiver_missing",
    "not_checked_in", "minor_rules", "not_eligible", "item_archived", "event_only", "borrower_blocked", "overdue",
    "borrow_limit", "lending_rules",
)
