"""Parity O-B2: tenant-dump field snapshot for the join-request change bookkeeping and plan join toggles.

Closed enums, workflow timestamps and a staff note to the applicant; none selects target authority. An open
`changes_requested` request is dropped on import like every other open admission state (target_projection_rows).
"""

EXTRA_FIELDS = {
    "makerspaces.MembershipRequest": frozenset({"changes_note", "changes_requested_at", "changes_rounds", "vouch_code"}),
    "makerspaces.MembershipPlan": frozenset({"join_photo", "join_phone", "join_state", "payment_mode", "payment_instructions", "renewal_requires_approval", "renewal_reask_answers", "renewal_reask_photo", "renewal_extra_grace_days", "renew_into", "renewal_smart_group"}),
    "makerspaces.MembershipTerm": frozenset({"renewal_held_at", "renewal_approved_at", "renewal_reasked_at"}),
}
