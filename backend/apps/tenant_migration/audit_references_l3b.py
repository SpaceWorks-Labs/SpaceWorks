"""Decision 223 (k), lane L3b audit meta ids: rows that travel remap; account ids are source snapshots."""
from .audit_references_targets import AuditReference, AuditReferenceDisposition

R = AuditReferenceDisposition.REMAP
S = AuditReferenceDisposition.SOURCE_LOCAL_SNAPSHOT

EDGES = {
    ("membership.volunteer_credit_applied", "payment_id"): AuditReference(R, "payments.Payment"),
    ("membership.volunteer_credit_applied", "renewal_term_id"): AuditReference(R, "makerspaces.MembershipTerm"),
    ("membership.volunteer_credit_renewal_linked", "renewal_term_id"): AuditReference(R, "makerspaces.MembershipTerm"),
    ("membership.volunteer_credit_restored", "renewal_term_id"): AuditReference(R, "makerspaces.MembershipTerm"),
    ("membership.volunteer_credit_restored", "replacement_id"): AuditReference(R, "makerspaces.VolunteerCredit"),
    ("membership.volunteer_credit_restored", "payment_id"): AuditReference(R, "payments.Payment"),
    ("booking.organization_linked", "organization_id"): AuditReference(S, "organizations.Organization"),
}
