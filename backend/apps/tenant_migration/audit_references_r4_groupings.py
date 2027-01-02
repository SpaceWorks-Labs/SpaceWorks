"""Decision 960 audit meta ids: dimensions, values, smart groups and memberships travel with the space and remap."""
from .audit_references_targets import AuditReference, AuditReferenceDisposition

R = AuditReferenceDisposition.REMAP
DIM, VAL, SMART = "groupings.GroupingDimension", "groupings.GroupingValue", "groupings.SmartGroup"
MEMBERSHIP = "makerspaces.MakerspaceMembership"

EDGES = {
    ("grouping.dimension_created", "dimension_id"): AuditReference(R, DIM),
    ("grouping.dimension_updated", "dimension_id"): AuditReference(R, DIM),
    ("grouping.dimension_archived", "dimension_id"): AuditReference(R, DIM),
    ("grouping.dimension_restored", "dimension_id"): AuditReference(R, DIM),
    ("grouping.value_created", "value_id"): AuditReference(R, VAL),
    ("grouping.value_created", "parent_id"): AuditReference(R, VAL),
    ("grouping.value_created", "dimension_id"): AuditReference(R, DIM),
    ("grouping.value_updated", "value_id"): AuditReference(R, VAL),
    ("grouping.value_archived", "value_id"): AuditReference(R, VAL),
    ("grouping.value_restored", "value_id"): AuditReference(R, VAL),
    ("grouping.smart_group_created", "smart_group_id"): AuditReference(R, SMART),
    ("grouping.smart_group_updated", "smart_group_id"): AuditReference(R, SMART),
    ("grouping.smart_group_archived", "smart_group_id"): AuditReference(R, SMART),
    ("grouping.smart_group_restored", "smart_group_id"): AuditReference(R, SMART),
    ("membership.grouping_changed", "membership_id"): AuditReference(R, MEMBERSHIP),
    ("membership.grouping_changed", "dimension_id"): AuditReference(R, DIM),
    ("membership.grouping_changed", "from_value_id"): AuditReference(R, VAL),
    ("membership.grouping_changed", "to_value_id"): AuditReference(R, VAL),
    ("staff.grouping_scope_changed", "membership_id"): AuditReference(R, MEMBERSHIP),
    ("staff.grouping_scope_changed", "value_ids"): AuditReference(R, VAL),
    ("staff.grouping_scope_changed", "from_value_ids"): AuditReference(R, VAL),
}
