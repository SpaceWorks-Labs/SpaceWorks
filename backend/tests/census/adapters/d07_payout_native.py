"""Payee and payout money is session-only: a native device grant is refused with 403 `full_session_required` (decision 226g).

`apps/payments/payout_session.py:full_session` names "native device grant" beside API clients and person credentials, and
`apps/payments/event_payouts/authority.py:authorize` (line 23) and `apps/event_reimbursements/http.py:check_read` apply it BEFORE any
standing, membership or object lookup. So on the native transport these routes cannot reach their home control: every role, and every
foreign / missing id, receives the same refusal. The browser legs are untouched and keep their full role and slot assertions.
"""
from types import SimpleNamespace
from uuid import UUID

REFUSAL = (403, "full_session_required")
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
    return transport == "native" and op.bare_name in STAFF_ROUTES | MEMBER_ROUTES


def assert_slot_refused(op, send, client, prepared, selector, foreign, missing, answer):
    """Foreign and missing ids get one identical session refusal and nothing is written."""
    from tests.census.guard_census_D07 import no_domain_writes
    responses = []
    for target in (foreign, missing):
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=prepared.body, query=prepared.query,
                                  bindings={**prepared.bindings, selector: target}))
    assert [answer(r) for r in responses] == [REFUSAL] * 2, (op.key, [(answer(r), r.data) for r in responses])
    assert responses[0].data == responses[1].data, [r.data for r in responses]


def assert_role_refused(op, world, clients, roles, refused_request, answer):
    """Every role is refused before its action is read; the home manager's refusal is exactly the session one."""
    prepared = SimpleNamespace(operation=op, body=None, bindings={"makerspace_id": world.home.pk}, query=None)
    for role in roles:
        response = refused_request(clients[role.slug], prepared)
        got = answer(response)
        if role.slug == "space_manager":
            assert got == REFUSAL, (op.key, role.slug, got, response.data)
        else:  # a member session may be stopped earlier by the native surface policy, but never admitted
            assert got[0] == 403 and got[1] in {"full_session_required", "permission_denied"}, (op.key, role.slug, got, response.data)
