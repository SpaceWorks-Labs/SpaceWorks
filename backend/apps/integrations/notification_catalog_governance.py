"""Platform governance support; wire aliases remain compatible with retained logs.

Tenant summary choices never disable operator controls, billing or quota mail.
Authentication links and invitations deliberately keep their fixed wording.
"""
CONTROL_EVENTS = ("suspended", "unsuspended", "read_only", "read_only_lifted")
REVIEW_EVENTS = ("submitted", "approved", "declined", "changes_requested", "suspended", "reactivated")
HOSTING_EVENTS = ("new", "accepted", "created", "rejected")
LIMIT_EVENTS = ("platform_limit.warning", "platform_limit.reached")

DESCRIPTORS = tuple({"key": "platform.space_" + kind, "event": "space_control_" + kind,
    "source_kind": "platform.governance", "audience": "space_manager", "media": ("email",),
    "rooms": False, "default_on": True, "timing": "immediate", "quiet_hours": False,
    "digest": "never", "unsupported_reason": "platform_control_uses_independent_mail",
    "policy_owner": "platform", "recipient_policy": "current_space_managers"} for kind in CONTROL_EVENTS)
DESCRIPTORS += tuple({"key": "platform.organization_review_" + kind,
    "event": "organization_review_" + kind, "source_kind": "platform.governance",
    "audience": "superadmin" if kind == "submitted" else "applicant", "media": ("email",),
    "rooms": False, "default_on": True, "timing": "immediate", "quiet_hours": False,
    "digest": "never", "unsupported_reason": "private_governance_mail",
    "policy_owner": "platform", "recipient_policy": "current_superadmins" if kind == "submitted" else "applicant"}
    for kind in REVIEW_EVENTS)
DESCRIPTORS += tuple({"key": "platform.hosting_request_" + kind, "event": "hosting_request_" + kind,
    "source_kind": "hosting_request", "audience": "superadmin" if kind == "new" else "applicant",
    "media": ("email",), "rooms": False, "default_on": True, "timing": "immediate", "quiet_hours": False,
    "digest": "never", "unsupported_reason": "private_governance_mail", "policy_owner": "platform",
    "recipient_policy": "current_superadmins" if kind == "new" else "confirmed_request_contact"}
    for kind in HOSTING_EVENTS)
DESCRIPTORS += tuple({"key": event, "event": event, "source_kind": "platform.limit",
    "audience": "space_manager_and_superadmin", "media": ("in_app",), "rooms": False, "default_on": True,
    "timing": "immediate", "quiet_hours": False, "digest": "never", "policy_owner": "platform",
    "recipient_policy": "current_space_managers_and_superadmins",
    "unsupported_reason": "quota_mail_has_separate_operations_quota_warning_receipt"} for event in LIMIT_EVENTS)

TEMPLATE_EVENTS = frozenset(item["event"] for item in DESCRIPTORS)


def descriptor(event):
    return next((item for item in DESCRIPTORS if item["event"] == event or item["key"] == event), None)
