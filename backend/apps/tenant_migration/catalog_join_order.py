"""Decision 975 (join package, lane A): tenant-dump field snapshot for join order, request-first and Hold.

Open `accepted_awaiting_form` and `held` requests are dropped on import like every other open admission state.
"""

EXTRA_FIELDS = {
    "makerspaces.MembershipRequest": frozenset({
        "form_due_at", "form_completed_at", "form_reminded_at", "hold_note", "hold_until", "held_at",
        "held_from_state", "via_invite"}),
    "makerspaces.MakerspaceMembershipSettings": frozenset({
        "join_order", "form_due_days", "auto_approve", "auto_approval_conditions"}),
    "makerspaces.MembershipPlan": frozenset({"join_order"}),
    # The invite link is dropped through data_export OMITTED_MODELS; listed for the field snapshot only.
    "makerspaces.MembershipInviteLink": frozenset({"grouping_values"}),
}
