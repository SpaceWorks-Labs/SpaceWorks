"""Parity O-B2: the "ask for changes" bookkeeping on a join request and the per-plan join-form toggles.

`changes_note` is staff-authored text sent to the applicant (not a credential, not a reference);
`changes_requested_at` and `changes_rounds` are workflow bookkeeping. The plan toggles are closed enums.
The applicant's phone / state / photo reference live inside the already-encrypted `application_answers`
snapshot, so no new personal-data column exists.
"""

EXTRA_FIELDS = {
    "makerspaces.MembershipRequest": "changes_note changes_requested_at changes_rounds vouch_code",
    "makerspaces.MembershipPlan": "join_photo join_phone join_state "
                                  "payment_mode payment_instructions renewal_requires_approval renewal_reask_answers renewal_reask_photo renewal_extra_grace_days renew_into renewal_smart_group",
    # FEAT-RENEWAL: stamps of when a held renewal was approved / re-confirmed (the actor is in the audit entry).
    "makerspaces.MembershipTerm": "renewal_held_at renewal_approved_at renewal_reasked_at",
}


def extend(fields):
    for label, extra in EXTRA_FIELDS.items():
        fields[label] += " " + extra
    return fields
