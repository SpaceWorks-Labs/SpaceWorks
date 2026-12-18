"""D02 family lane B: reimbursements, event payouts (finance and member) and the team-charge raise.

``HOOKS`` maps a route template prefix to ``builder(world, operation, actor)``, which leaves the per-route state in the
world through the real writers (d02b_chain / d02b_requests). ``VALUES`` maps the same prefixes to
``values(operation, serializer, world, bindings) -> dict`` for the facts only a live row knows (versions, payee
revision, hold id, cap): the loader merges it into d02_domain_inputs.values_for next to the other families' facts.

Lane D closed the three routes this lane could not (claim-review, team-charges-raise, payout-export changed intent):
see d02_family_d.py, d02_variants.py, d02_selector_proofs.py and d02_keyed_intent.py.
"""
from tests.census.adapters import d02b_chain as chain
from tests.census.adapters import d02d_claims as claims
from tests.census.adapters import d02b_requests as requests
from tests.census.adapters import d02b_values as values

ADMIN = "/api/v1/admin/events/<int:pk>/reimbursements/"
FINANCE = "/api/v1/admin/makerspaces/<int:makerspace_id>/event-payouts/"
MEMBER = "/api/v1/member/event-payouts/<uuid:obligation_id>/"


def _chain(builder):
    return lambda world, operation, actor: builder(world, chain.is_member(operation))


def _member_policy(world, operation, actor):
    chain.decided(world, True)
    chain.payout_policy(world)


def _admin(builder):
    return lambda world, operation, actor: builder(world)


HOOKS = {
    ADMIN + "programme/": lambda world, operation, actor: chain.chain(world),
    ADMIN + "requests/<int:request_id>/decide/": _admin(requests.second_request),
    ADMIN + "requests/<int:request_id>/direct-booking/": _admin(requests.second_request),
    ADMIN + "requests/<int:request_id>/direct-booking/cancel/": _admin(requests.booked),
    ADMIN + "staff-claims/": lambda world, operation, actor: chain.chain(world),
    ADMIN + "claims/<int:claim_id>/extend/": lambda world, operation, actor: chain.chain(world),
    ADMIN + "claims/<int:claim_id>/attendance-attestations/": _chain(chain.attended),
    ADMIN + "claims/<int:claim_id>/receipt-allocation-overrides/": _chain(chain.drafted),
    ADMIN + "claims/<int:claim_id>/correct-decision/": _chain(chain.decided),
    FINANCE + "<uuid:obligation_id>/record/": _chain(chain.verified),
    FINANCE + "entries/<uuid:entry_id>/amend/": _chain(chain.recorded),
    FINANCE + "<uuid:obligation_id>/cancel/": _chain(chain.decided),
    FINANCE + "<uuid:obligation_id>/payee/verify/": _chain(chain.payee),
    FINANCE + "<uuid:obligation_id>/payee/request-correction/": _chain(chain.payee),
    FINANCE + "<uuid:obligation_id>/payee/reveal/": _chain(chain.payee),
    FINANCE + "<uuid:obligation_id>/hold/": _chain(chain.decided),
    FINANCE + "<uuid:obligation_id>/release-hold/": _chain(chain.held),
    FINANCE + "<uuid:obligation_id>/acknowledge-eligibility/": _chain(chain.decided),
    FINANCE + "exports/": _chain(claims.two_verified),  # lane D: two ready obligations, so a shorter selection exists
    MEMBER + "payee/": _member_policy,
    MEMBER + "payee/reveal/": _chain(chain.payee),
    MEMBER + "payee-files/": lambda world, operation, actor: chain.payee(world, True, "bank_transfer"),
    MEMBER + "payee-files/<int:asset_id>/": _chain(chain.payee_file),
    MEMBER + "payee-files/<int:asset_id>/complete/": _chain(chain.payee_file),
}

BY_NAME = {
    "admin-event-reimbursement-programme": lambda world: values.programme_patch(world),
    "admin-event-reimbursement-request-decide": values.request_decide,
    "admin-event-reimbursement-direct-booking": values.direct_booking,
    "admin-event-reimbursement-direct-booking-cancel": values.direct_booking_cancel,
    "admin-event-reimbursement-staff-claim": values.staff_claim,
    "admin-event-reimbursement-claim-extend": values.claim_extend,
    "admin-event-reimbursement-attendance-attest": values.claim_attest,
    "admin-event-reimbursement-receipt-override": values.receipt_override,
    "admin-event-reimbursement-claim-correct-decision": values.correct_decision,
    "finance-event-payout-record": values.payout_record,
    "finance-event-payout-amend": values.payout_amend,
    "finance-event-payout-cancel": values.payout_cancel,
    "finance-event-payee-verify": lambda world: values.payee_review(world, correction=False),
    "finance-event-payee-request-correction": lambda world: values.payee_review(world, correction=True),
    "finance-event-payee-reveal": values.payee_reveal,
    "member-event-payee-reveal": values.payee_reveal,
    "finance-event-payout-hold": values.payout_hold,
    "finance-event-payout-release-hold": values.payout_release_hold,
    "finance-event-payout-acknowledge-eligibility": values.payout_acknowledge,
    "finance-event-payout-export": lambda world: {"expected_version": 0, "obligation_ids": [
        str(values.obligation(world).pk), str(claims.other_obligation(world).pk)]},
    "member-event-payout-payee": values.payee_put,
    "member-event-payee-file-create": values.payee_file_create,
    "member-event-payee-file-detail": values.payee_file_command,
    "member-event-payee-file-complete": values.payee_file_command,
}


def family_values(world, operation, serializer, bindings):
    """Facts for one family-B operation; {} for any other route."""
    # URL names are namespaced ("payments:finance-..."); BY_NAME holds the bare name (Operation.bare_name).
    name = str(getattr(operation, "name", "")).rsplit(":", 1)[-1]
    if name == "admin-event-reimbursement-programme":
        return values.programme_post(world) if operation.method == "POST" else values.programme_patch(world)
    if name == "member-event-payout-payee" and operation.method == "DELETE":
        # OwnerPayeeDeleteCommand carries only the obligation CAS version; the PUT facts are not fields of it.
        return {"expected_version": values.obligation(world).version}
    build = BY_NAME.get(name)
    return build(world) if build is not None else {}


VALUES = {prefix: family_values for prefix in HOOKS}
