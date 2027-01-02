"""Object-state declarations for the edit-flow guard (decision 1123).

``object_states(name)`` -> the ordered states an edit route must be tested in. Where a model has a
status field the states are DERIVED from its choices (a new status is a new gap automatically);
hand-listed states cover what no field names (an item with no units, an archived product).
Objects not declared here fall back to ``GENERIC`` -- the owning FLOW lane narrows them.
"""
from __future__ import annotations

GENERIC = ("live", "closed_or_archived")

# name -> (model label, field, hand-added extra states)
_DERIVED = {
    "InventoryAsset": ("inventory.InventoryAsset", "status", ()),
    "HardwareRequest": ("hardware_requests.HardwareRequest", "status", ()),
    "QrCode": ("boxes.QrCode", "status", ("external_source",)),
    "EvidencePhoto": ("evidence.EvidencePhoto", "consumption_state", ("retention_expired",)),
    "LoanWaitlistEntry": ("hardware_requests.LoanWaitlistEntry", "status", ()),
    "MergeIntent": ("accounts.AccountMergeIntent", "state", ()),  # FLOW-MEMBER
    "WorkOrder": ("maintenance.WorkOrder", "status", ()),  # FLOW-MACH (derived: a new status is a new gap)
    "StocktakeSession": ("operations.StocktakeSession", "status", ()),  # FLOW-LEND
    "QrPrintBatch": ("operations.QrPrintBatch", "status", ()),  # FLOW-LEND
    "ToBuyItem": ("procurement.ToBuyItem", "status", ()),  # FLOW-LEND
    "SelfHostMove": ("tenant_migration.SelfHostMoveRequest", "status", ()),  # FLOW-PLATFORM
    "HostingRequest": ("hosting_requests.HostingRequest", "status", ()),  # FLOW-PLATFORM
    "HostingInvoice": ("managed_hosting.HostingInvoice", "status", ()),  # FLOW-PLATFORM
    "BackupArchive": ("backup.BackupArchive", "status", ()),  # FLOW-PLATFORM
    "RestoreOperation": ("backup.RestoreOperation", "stage", ()),  # FLOW-PLATFORM
    "ExportJob": ("data_export.DataExportJob", "status", ()),  # FLOW-PLATFORM
    "Event": ("events.Event", "status", ()),  # FLOW-EVENTS
    "EventSeries": ("events.EventSeries", "status", ()),  # FLOW-EVENTS
    "ProgrammeCard": ("id_programmes.IdProgrammeCard", "status", ()),  # EVT-GAP-CD
    "PhotoBatch": ("card_designs.CardPhotoBatch", "state", ()),  # EVT-GAP-CD
    "CardJob": ("card_designs.CardJob", "state", ()),  # EVT-GAP-CD
}

# name -> states no model field names
_HAND = {
    "InventoryProduct": (
        "in_stock", "reserved", "issued", "partially_returned", "damaged", "lost", "needs_fix",
        "archived", "individual_no_units", "consumable", "hidden_from_public", "has_open_requests",
    ),
    "Category": ("empty", "has_products", "archived"),
    "Box": ("empty", "holds_items", "linked_to_open_request", "archived"),
    "DirectLoan": ("issued", "partially_returned", "returned", "overdue", "closed_with_issue"),
    "Command": ("run", "rerun_idempotent"),
    "AdminAction": ("allowed_rows", "refused_rows"),
    "ProductImage": ("primary", "secondary", "none_yet"),
    # FLOW-STAFF (decision 1122): staff authority and people editing.
    "StaffRow": ("active", "revoked"),
    "StaffInvitation": ("open", "expired", "accepted", "revoked"),
    "Account": ("active", "restricted"),
    "CommunityMembership": ("active", "revoked"),
    "OrgAuthority": ("linked", "unlinked"),
    "MemberUnit": ("active", "archived"),
    "MembershipPlan": ("active", "archived"),
    "MembershipTitle": ("active", "archived"),
    "MembershipTerm": ("active", "cancelled"),
    "ErasureRequest": ("requested", "decided"),
    "ClaimCode": ("active", "revoked"),
    "OrgMembership": ("active", "suspended"),
    "MemberCard": ("active", "revoked"),
    "StaffCard": ("active", "revoked"),
    "ImportedRow": ("new", "existing"),
    "ImportReview": ("pending", "decided"),
    "PlatformAccount": ("active", "disabled"),
    "NotificationDestination": ("active", "inactive"),  # FLOW-MEMBER
    "Passkey": ("registered", "last_factor", "switched_off"),  # FLOW-MEMBER
    "PhoneNumber": ("unlinked", "unverified", "verified", "owned_by_other", "switched_off"),  # FLOW-MEMBER
    "SmartGroup": ("live", "archived", "used_by_plan"),  # FLOW-MEMBER
    "GroupingDimension": ("live", "archived"),  # FLOW-MEMBER
    "GroupingValue": ("live", "archived", "has_children"),  # FLOW-MEMBER
    "MemberDetails": ("active_member", "no_form", "suspended_or_revoked", "switched_off"),  # FLOW-MEMBER
    "MfaState": ("not_enrolled", "enrolled", "staff_required"),  # FLOW-MEMBER
    "DeviceGrant": ("active", "revoked"),  # FLOW-MEMBER
    "OAuthApp": ("active", "inactive", "has_connections"),  # FLOW-MEMBER
    "ReauthProof": ("none", "fresh", "expired"),  # FLOW-MEMBER
    "PushDevice": ("active", "inactive"),  # FLOW-MEMBER
    "MemberPause": ("none", "member_pause", "staff_pause"),  # FLOW-MEMBER
    "MemberPlacement": ("unplaced", "placed"),  # FLOW-MEMBER
    "StaffScope": ("unscoped", "scoped"),  # FLOW-MEMBER
    "SpaceNotice": ("scheduled", "live", "ended", "removed"),  # FLOW-MEMBER
    "AnalyticsLogin": ("no_login", "has_login"),  # FLOW-MEMBER
    "EligibilityRule": ("unset", "set"),  # FLOW-MEMBER
    "MessagingConsent": ("none", "opted_in", "opted_out", "phone_unverified", "no_sender"),  # FLOW-MEMBER
    "EventRole": ("none", "active", "lost"),  # FLOW-MEMBER
    "InboxRow": ("visible", "snoozed", "archived"),  # FLOW-MEMBER
    # FLOW-MEMBER (decision 1122): membership plans and member tests (quizzes).
    "MembershipPlan": ("active", "inactive", "archived"),
    "Quiz": ("live", "has_attempts", "archived"),
    # FLOW-MACH (decisions 1124/1131/1136): machines, bookable spaces and warranties.
    "Machine": ("active", "retired"),
    "BookableSpace": ("active", "has_upcoming_bookings", "inactive"),
    "Warranty": ("active", "expired", "unknown"),
    # FLOW-EVENTS (decision 1123): event-family objects whose edit rules depend on sales and participation.
    "TicketType": ("unsold", "held_by_checkout", "sold"),
    "Prize": ("unawarded", "awarded_published"),
    "CheckInList": ("live", "archived"),
    "VolunteerShift": ("open", "full_with_waitlist", "closed"),
    # EVT-GAP-CD: event ID cards (the organiser photo/cutout routes).
    "EventIdCard": ("active", "revoked"),
}


# Objects whose edit states are just live / closed_or_archived (lanes add theirs here when it is true).
_GENERIC_OBJECTS = ()


def _choices(label: str, field: str) -> tuple:
    from django.apps import apps

    model = apps.get_model(label)
    return tuple(value for value, _ in model._meta.get_field(field).choices)


def object_states(name: str) -> tuple:
    if name in _DERIVED:
        label, field, extra = _DERIVED[name]
        return _choices(label, field) + tuple(extra)
    return tuple(_HAND.get(name, GENERIC))


def known_objects() -> set:
    return set(_DERIVED) | set(_HAND) | set(_GENERIC_OBJECTS) | {"generic"}
