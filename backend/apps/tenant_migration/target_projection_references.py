"""Target seed resolution and foreign-key authority policies."""

from .target_projection_types import ForeignKeyPolicy, ReferenceDisposition, SeededResolution


SEEDED_RESOLUTIONS = {
    "inventory.Category": SeededResolution(
        lookup_fields=("slug",),
        archive_update_fields=("name", "display_order", "icon", "loan_days", "max_renewals", "created_at", "updated_at"),
        reason="Resolve seeded placeholders by slug while retaining tenant-edited presentation and loan terms.",
    ),
    "machines.MachineType": SeededResolution(
        lookup_fields=("slug",),
        archive_update_fields=(),
        definition_fingerprint_fields=("name", "icon", "is_builtin", "managing_action", "capability_config"),
        reason="Only an identical global built-in definition may resolve to a target global type.",
    ),
}


FK_POLICIES = {
    ("events.EventCertificateTemplateRevision", "artwork"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Revisions only reference promoted artwork; remap its retained identity.",
    ),
    ("events.EventCertificateLibraryRevision", "artwork"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Library revisions only reference promoted artwork (library.require_artworks); remap its retained identity.",
    ),
    ("makerspaces.MembershipAdditionalRole", "role"): ForeignKeyPolicy(ReferenceDisposition.DROP_ROW, "Source roles never become target authority."),
    ("machines.MembershipMachineTypeScope", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.DROP_ROW, "A resolved type must not revive source authority."),
    ("inventory.InventoryProduct", "category"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the category slug resolution map."),
    ("integrations.DestinationCategoryScope", "category"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the category slug resolution map."),
    ("integrations.RecipientCategoryScope", "category"): ForeignKeyPolicy(ReferenceDisposition.DROP_ROW, "The owning recipient scope is dropped."),
    ("makerspaces.MakerspaceMembership", "assigned_role"): ForeignKeyPolicy(ReferenceDisposition.REMAP_TARGET_MEMBER, "Every imported membership is reduced to the target Member role."),
    ("makerspaces.MembershipRequest", "assigned_role"): ForeignKeyPolicy(ReferenceDisposition.REMAP_TARGET_MEMBER, "Archived requests may reference only the target Member role."),
    ("makerspaces.MembershipVouch", "request"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Remap retained application history; vouches for dropped open applications do not travel.",
    ),
    # Parity O-B1: the unit an applicant chose follows its application, so an open application's choice is dropped with it.
    ("makerspaces.MembershipRequestUnit", "request"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Remap retained application history; the unit choice of a dropped open application does not travel.",
    ),
    # Decision 990: an attached application file follows its retained application.
    ("makerspaces.MembershipApplicationFile", "request"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Remap retained application history; the file of a dropped open application does not travel.",
    ),
    # Groupings and join answers: a grouping value chosen on an application follows that application; a member
    # answer only remembers which application it came from, so it keeps no link once an open one is dropped.
    ("groupings.RequestGroupingValue", "request"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Remap retained application history; the grouping values of a dropped open application do not travel.",
    ),
    ("member_answers.MemberAnswer", "source_request"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Remap the retained application; an answer whose open application was dropped keeps no link.",
    ),
    # Machine access grants and event machine links name a machine type, which resolves like every other type reference.
    ("machines.MachineAccessGrant", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("events.MachineEventLink", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    # Release 2 L4: both point at application history, which is remapped like a vouch's request.
    ("makerspaces.ImportedMember", "invitation"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Remap the retained invitation; an imported member whose open invite was dropped keeps no link.",
    ),
    ("makerspaces.MembershipTerm", "admission_request"): ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED,
        "Remap the retained application the term was sold through.",
    ),
    ("integrations.NotificationRecipient", "role"): ForeignKeyPolicy(ReferenceDisposition.DROP_ROW, "All explicit recipient rules are dropped."),
    ("machines.Machine", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("machines.MachineConsumablePool", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("machines.MakerspaceMachineTypePricing", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("machines.ServiceQueue", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("machines.MakerspaceMachineTypePolicy", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("machines.CertificationType", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("bookings.BookableSpace", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("procurement.ToBuyItem", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("integrations.MachineTypeEmailTemplate", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("integrations.DestinationMachineTypeScope", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map."),
    ("integrations.RecipientMachineTypeScope", "machine_type"): ForeignKeyPolicy(ReferenceDisposition.DROP_ROW, "The owning recipient scope is dropped."),
    ("integrations.RecipientMachineTypeScope", "recipient"): ForeignKeyPolicy(ReferenceDisposition.DROP_ROW, "The parent recipient is dropped."),
    ("integrations.RecipientMachineScope", "recipient"): ForeignKeyPolicy(ReferenceDisposition.DROP_ROW, "The parent recipient is dropped."),
    ("integrations.RecipientCategoryScope", "recipient"): ForeignKeyPolicy(ReferenceDisposition.DROP_ROW, "The parent recipient is dropped."),
}


DROPPED_NOTIFICATION_RECIPIENT_KINDS = frozenset(
    {"role", "requester", "members", "user"}
)

from .projection_wp4 import FK_POLICIES as WP4_FK_POLICIES
FK_POLICIES.update(WP4_FK_POLICIES)
from .catalog_r2_l5 import fk_policies as _r2_l5_fk_policies  # noqa: E402
FK_POLICIES.update(_r2_l5_fk_policies(ForeignKeyPolicy, ReferenceDisposition))
# Release 2 L23: a machine session's type resolves through the built-in/custom type map.
FK_POLICIES[("machines.MachineSession", "machine_type")] = ForeignKeyPolicy(
    ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map.")
# Release 2 L16: technician coverage and default recipients resolve their type the same way.
for _l16_model in ("maintenance.TechnicianCoverage", "maintenance.TechnicianDefault"):
    FK_POLICIES[(_l16_model, "machine_type")] = ForeignKeyPolicy(
        ReferenceDisposition.REMAP_RESOLVED, "Use the built-in/custom machine type map.")
# r2-idcards-best: a signatory's signature is finalised (promoted) artwork, like a revision's artwork.
FK_POLICIES[("events.EventCertificateSignatory", "signature")] = ForeignKeyPolicy(
    ReferenceDisposition.REMAP_RESOLVED, "Signatures reference promoted artwork only; remap its retained identity.")
