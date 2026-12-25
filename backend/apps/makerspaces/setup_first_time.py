"""Whether a space is new, so that setup may still give it the installer's settings (persona-fx-setup-r3 F1).

New means: nothing was used and nothing was chosen. Whatever is not known to be part of making a space, or of the first
steps of the guided setup, counts as a choice, so a kind of change nobody thought of leaves the space as it is. The
answer holds only while the caller has the space locked.
"""
from django.apps import apps

from apps.audit.models import AuditLog

from .setup_areas import ALWAYS_MODULES

# Making a space, its address, its look, and asking the first people in.
HARMLESS = ("makerspace.created", "organization.link_created", "space_control.space_onboarded",
            "makerspace.logo_attached", "makerspace.logo_cleared", "makerspace.cover_attached",
            "makerspace.cover_cleared", "makerspace.website_origins_updated",
            "makerspace.installer_frontend_configured")
HARMLESS_FAMILIES = ("hosting_request.", "staff_invitation.", "makerspace.domain_", "makerspace.subdomain_")
# Name, place and hours come before the areas in the guided setup.
FIRST_STEPS = {"name", "location", "timezone", "country", "opening_hours", "support_email", "default_currency"}
# What a space in use has, also when its audit log says nothing (a move, an import, an old version).
USED = (("hardware_requests.HardwareRequest", {}), ("inventory.InventoryProduct", {}), ("machines.Machine", {}),
        ("events.Event", {}), ("bookings.BookableSpace", {}), ("makerspaces.MembershipPlan", {}),
        ("makerspaces.MakerspaceLoanPolicy", {}), ("makerspaces.MakerspaceMembershipSettings", {"configured": True}),
        ("integrations.NotificationTimingPolicy", {}), ("machines.MakerspaceMachineTypePolicy", {}))


def _was_a_choice(action, meta):
    meta = meta if isinstance(meta, dict) else {}
    if action in ("makerspace.updated", "makerspace.profile_updated"):
        fields = meta.get("fields")
        return not isinstance(fields, list) or not set(fields) <= FIRST_STEPS
    if action == "control.object_added":
        return meta.get("model") != "makerspaces.makerspace"
    if action == "makerspace.capabilities_changed":  # a hosted space gets Email for the invitation of its manager
        before, after = (meta.get(key) if isinstance(meta.get(key), dict) else {} for key in ("before", "after"))
        if set(before.get("features") or ()) != set(after.get("features") or ()):
            return True
        old, new = set(before.get("modules") or ()), set(after.get("modules") or ())
        return not old or not old <= new or not new - old <= ALWAYS_MODULES
    return True


def is_new(space):
    """Nobody has used this space or chosen anything in it. In doubt it is not new."""
    if any(apps.get_model(label)._base_manager.filter(makerspace=space, **also).exists() for label, also in USED):
        return False
    people = apps.get_model("makerspaces.MakerspaceMembership")._base_manager.filter(makerspace=space)
    if people.values("user_id").distinct().count() > 1:  # the first of the staff only
        return False
    rows = AuditLog.objects.filter(makerspace=space).exclude(action__in=HARMLESS)
    for family in HARMLESS_FAMILIES:
        rows = rows.exclude(action__startswith=family)
    return not any(_was_a_choice(action, meta) for action, meta in rows.values_list("action", "meta").iterator())
