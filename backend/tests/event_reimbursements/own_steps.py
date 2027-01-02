"""Every staff step of a reimbursement, from the request to the recorded payment (decision 2245).

A new step must be added here; ``test_own_steps_b22`` fails until it is, and until the shared
"not your own" check covers it.
"""

# Route -> the service steps behind it (package, file, function).
R, P = "event_reimbursements", "payments/event_payouts"
STAFF_STEPS = {
    "admin-event-reimbursement-request-decide": [(R, "award_workflow", "decide")],
    "admin-event-reimbursement-direct-booking": [(R, "direct_booking", "record")],
    "admin-event-reimbursement-direct-booking-cancel": [(R, "direct_booking", "cancel")],
    "admin-event-reimbursement-claim-review": [(R, "claim_workflow", "recommend"), (R, "claim_decisions", "decide")],
    "admin-event-reimbursement-claim-correct-decision": [(R, "claim_decisions", "decide")],
    "admin-event-reimbursement-claim-extend": [(R, "claim_commands", "extend")],
    "admin-event-reimbursement-attendance-attest": [(R, "claim_commands", "attest")],
    "admin-event-reimbursement-receipt-override": [(R, "claim_commands", "receipt_override")],
    "finance-event-payout-record": [(P, "payout_workflow", "_append")],
    "finance-event-payout-amend": [(P, "payout_workflow", "_append")],
    "finance-event-payout-cancel": [(P, "obligation_workflow", "cancel_unpaid")],
    "finance-event-payee-verify": [(P, "payee_workflow", "review")],
    "finance-event-payee-request-correction": [(P, "payee_workflow", "review")],
    "finance-event-payee-reveal": [(P, "payee_workflow", "reveal")],
    "finance-event-payout-hold": [(P, "eligibility_workflow", "hold")],
    "finance-event-payout-release-hold": [(P, "eligibility_workflow", "hold")],
    "finance-event-payout-acknowledge-eligibility": [(P, "eligibility_workflow", "acknowledge")],
}
# Not a ``command``: a batch of many people's payouts. It calls the check itself.
BATCH_STEPS = {"finance-event-payout-export": (P, "exports", "create")}
# Asking for money is the member's own act, also through the staff form.
ASKING = {"admin-event-reimbursement-staff-claim": (R, "staff_claims", "file_claim")}
# About the event's money, not one person's.
NO_PERSON = {
    "admin-event-reimbursement-programme": [(R, "programme_workflow", "create_or_get"), (R, "programme_workflow", "configure")],
    "admin-event-reimbursement-crew-pool": [(R, "pools", "create_crew_pool")],
}
# Staff services without a route of their own.
UNROUTED = [(R, "claim_finality", "finalize_terminal"), (R, "payout_preflight", "refresh")]
