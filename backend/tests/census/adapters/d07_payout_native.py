"""Exact native refusals for the committed payout and payee slot probes (226g)."""

REFUSAL = (403, "full_session_required")
#: Decision 2471: staff writes about prize money and an event's budget ask for the session of the list beside them.
PAYOUT_WRITES = frozenset({
    ("events-programme-admin-prize-payouts", "POST"), ("events-programme-admin-prize-payouts-reverse", "POST"),
    ("events-programme-admin-peoples-choice-payouts", "POST"), ("events-programme-admin-prize-split", "POST"),
    ("events-programme-admin-prize-fulfil", "POST"), ("events-programme-admin-prize-forfeit", "POST"),
    ("events-programme-admin-prize-recovery-resolve", "POST"), ("events-programme-admin-prize-claim-verify", "POST"),
    ("finance-event-budget", "PUT"),
})
STAFF_ROUTES = frozenset({
    "finance-event-payout-record", "finance-event-payout-amend", "finance-event-payout-cancel", "finance-event-payout-hold",
    "finance-event-payout-release-hold", "finance-event-payout-acknowledge-eligibility", "finance-event-payout-export",
    "finance-event-payout-export-download", "finance-event-payee-verify", "finance-event-payee-request-correction",
    "finance-event-payee-reveal", "finance-event-attachment-download",
})
MEMBER_ROUTES = frozenset({
    "member-event-payee-reveal", "member-event-payee-file-create", "member-event-payee-file-detail",
    "member-event-payee-file-complete", "member-event-payout-payee",
})


def native_session_refused(op, transport):
    return transport == "native" and (
        op.bare_name in STAFF_ROUTES | MEMBER_ROUTES or (op.bare_name, op.method) in PAYOUT_WRITES)


def assert_slot_refused(op, send, client, prepared, selector, foreign, missing, answer):
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes

    expected = REFUSAL
    if selector in {"makerspace_id", "makerspace_pk"}:
        expected = (403, "permission_denied")
    elif selector in {"entry_id", "obligation_id"}:
        # Finance resolves the child in the selected space before authorize().
        # The native member route resolves the obligation's tenant at admission.
        expected = (403, "permission_denied") if op.bare_name in MEMBER_ROUTES else (404, "not_found")

    before = domain_audit_count()
    responses = []
    for target, wanted in ((prepared.bindings[selector], REFUSAL), (foreign, expected), (missing, expected)):
        with no_domain_writes(route_name=op.bare_name):
            response = send(client, op, body=prepared.body, query=prepared.query,
                            bindings={**prepared.bindings, selector: target})
        assert answer(response) == wanted, (op.key, selector, target, wanted, answer(response), response.data)
        assert domain_audit_count() == before
        responses.append(response)
    assert responses[1].content == responses[2].content
