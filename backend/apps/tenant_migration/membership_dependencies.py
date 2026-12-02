"""Literal classification of rows that cannot survive without a membership."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MembershipDependency:
    retained_by_import: bool
    reason: str

MEMBERSHIP_DEPENDENT_MODELS = {
    "accounts.MemberClaimCode": MembershipDependency(
        retained_by_import=False,
        reason="Transient claim credentials are omitted from tenant archives.",
    ),
    "events.MemberCalendarFeed": MembershipDependency(
        retained_by_import=False,
        reason=(
            "A deployment-local bearer credential over the member's registration history. "
            "It is already omitted from tenant archives, so a restored tenant reissues it "
            "rather than carrying a live subscribable token across deployments."
        ),
    ),
    "makerspaces.MemberProfile": MembershipDependency(
        retained_by_import=True,
        reason="A member profile is owned by one non-null makerspace membership.",
    ),
    "makerspaces.MembershipTerm": MembershipDependency(
        retained_by_import=True,
        reason="A term records what one membership was sold and when; it travels with the membership.",
    ),
    "machines.CertificationGrant": MembershipDependency(
        retained_by_import=True,
        reason="A certification grant records that one membership was trained; it travels with the membership.",
    ),
    "makerspaces.MembershipAdditionalRole": MembershipDependency(
        retained_by_import=False,
        reason="Staff authority is dropped on import; every imported membership becomes Member.",
    ),
    "machines.MembershipMachineScope": MembershipDependency(
        retained_by_import=False,
        reason="A staff member's per-machine reach is authority and is dropped on import.",
    ),
    "machines.MembershipMachineTypeScope": MembershipDependency(
        retained_by_import=False,
        reason="A Machine Manager's per-person type reach is authority and is dropped on import.",
    ),
    # Release 2 L4: membership lifecycle rows are exported with the space and travel with
    # their membership.
    "makerspaces.MembershipConsent": MembershipDependency(
        retained_by_import=True,
        reason="The consent ledger records what one membership agreed to; it travels with the membership.",
    ),
    "makerspaces.MembershipErasureRequest": MembershipDependency(
        retained_by_import=True,
        reason="An erasure request is one membership's privacy history; it travels with the membership.",
    ),
    "makerspaces.MembershipRecord": MembershipDependency(
        retained_by_import=True,
        reason="A membership's record fields belong to that membership; they travel with it.",
    ),
    "makerspaces.MembershipTermStatusEvent": MembershipDependency(
        retained_by_import=True,
        reason="Append-only term history of one membership; it travels with the membership.",
    ),
    "makerspaces.MembershipTitleAssignment": MembershipDependency(
        retained_by_import=True,
        reason="A title held by one membership; it travels with the membership.",
    ),
    # Join package (decisions 7 and 10): a member's durable answers and their reminder bookkeeping.
    "member_answers.MemberAnswer": MembershipDependency(
        retained_by_import=True,
        reason="A member's own answers to the join form; they travel with the membership.",
    ),
    "member_answers.MemberDetailsReminder": MembershipDependency(
        retained_by_import=True,
        reason="Nudge bookkeeping of one membership; it travels with the membership (counters reset on import).",
    ),
    # Decision 975 (JOIN-B): a member's graded test attempts.
    "forms_quiz.QuizAttempt": MembershipDependency(
        retained_by_import=True,
        reason="A member's own test attempts; they travel with the membership.",
    ),
    # Decision 960 (groupings) and 976 (membership pause), classified at integration.
    "groupings.MembershipGroupingValue": MembershipDependency(
        retained_by_import=True,
        reason="The value one membership holds in a grouping dimension; it travels with the membership and the dimension.",
    ),
    "groupings.StaffGroupingScope": MembershipDependency(
        retained_by_import=False,
        reason="A staff member's grouping reach narrows authority, and staff authority is dropped on import.",
    ),
    "makerspaces.MembershipFreeze": MembershipDependency(
        retained_by_import=True,
        reason="The pause history of one membership; it travels with the membership.",
    ),
    # Parity O-B1 (member units): a member's unit and a staff member's unit scope travel with their membership.
    "makerspaces.MembershipUnit": MembershipDependency(
        retained_by_import=True,
        reason="The unit one membership belongs to; it travels with the membership and the unit tree.",
    ),
    "makerspaces.StaffUnitScope": MembershipDependency(
        retained_by_import=True,
        reason=(
            "A staff-track membership's unit scope travels with that membership; it only narrows what the "
            "target role already grants and is inert while the target's unit_scoped_staff switch is off."
        ),
    ),
}
