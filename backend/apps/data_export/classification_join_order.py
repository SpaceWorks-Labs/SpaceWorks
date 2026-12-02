"""Decision 975 (join package, lane A): join order, request-first, automatic approval and Hold.

Closed enums, workflow timestamps and a staff note the applicant reads (`hold_note`, like `changes_note`); none is a
credential or a reference to another object. `auto_approval_conditions` is a bounded allow-listed list that names a
smart group or unit of the SAME space by id, so it is reset on tenant import (target staff choose them again).
"""

EXTRA_FIELDS = {
    "makerspaces.MembershipRequest": "form_due_at form_completed_at form_reminded_at hold_note hold_until held_at "
                                     "held_from_state via_invite",
    "makerspaces.MakerspaceMembershipSettings": "join_order form_due_days auto_approve auto_approval_conditions",
    "makerspaces.MembershipPlan": "join_order",
}


def extend(fields):
    for label, extra in EXTRA_FIELDS.items():
        fields[label] += " " + extra
    return fields
