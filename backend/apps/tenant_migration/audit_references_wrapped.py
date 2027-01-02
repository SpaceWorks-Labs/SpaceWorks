"""Ids that audit metadata carries through a helper function, or under a name that does not say so (B08-r2 F3)."""
from .audit_references_targets import AuditReference, AuditReferenceDisposition

R = AuditReferenceDisposition.REMAP
S = AuditReferenceDisposition.SOURCE_LOCAL_SNAPSHOT


def _edges(disposition, model, *edges):
    return {edge: AuditReference(disposition, model) for edge in edges}


_UNDELIVERED = tuple(f"devices.adapter_command_{state}" for state in ("ack_refused", "delivery_failed", "expired"))

EDGES = {
    **_edges(R, "machines.ServiceRequestFile", ("devices.adapter_job_file_fetched", "files")),
    **_edges(R, "events.EventOrderSeat", ("event.order_attendees_updated", "seats")),
    **_edges(R, "events.EventPageRevision", ("event.website_released", "published_revision_id"),
             ("event.website_unreleased", "published_revision_id")),
    **_edges(R, "events.EventSessionIdentity", ("event.website_delay_changed", "session_id")),
    **_edges(R, "events.HackathonTeam", ("event.hackathon.team_member_moved", "from_team_id"),
             ("event.hackathon.team_member_moved", "to_team_id")),
    **_edges(R, "hardware_requests.HardwareRequestItem", ("public_tool.problem_reported", "quarantined[].id"),
             ("problem_report.triaged", "quantities[].item_id")),
    **_edges(R, "inventory.InventoryProduct", ("public_tool.problem_reported", "quarantined[].product_id")),
    # People are never rebound inside immutable history.
    **_edges(S, "accounts.User",
             ("machine.operator_assigned", "user_id"), ("machine.operator_updated", "user_id"),
             ("machine.operator_removed", "user_id"),
             ("devices.adapter_kiosk_started", "member_id"), ("devices.adapter_kiosk_ended", "member_id"),
             ("event.hackathon.review_assigned", "reviewer_id"),
             ("event.hackathon.team_leadership_transferred", "new_leader_id"),
             ("event.hackathon.team_leave_cancelled_registration", "member_id")),
    # Adapter bindings, commands and players stay on this server, and so do the ids a device made up.
    **_edges(S, "presence.AnthiasPlayer", ("presence.display_players_changed", "players")),
    **_edges(S, "devices.AdapterBinding", *((action, "binding_id") for action in _UNDELIVERED),
             ("devices.adapter_offline_decision_flagged", "binding_id")),
    **_edges(S, "devices.AdapterCommand", *((action, "command_id") for action in _UNDELIVERED)),
    **_edges(S, None, ("devices.adapter_offline_decision_flagged", "operation_id"),
             ("devices.adapter_offline_decisions_reconciled", "operation_ids"),
             ("devices.adapter_usage_logged", "operation_id"),
             ("events.answers.reopened", "archive_id"),  # one of several kinds; archive_kind says which
             ("account.authority_notice_queued", "revision")),  # "event-grant:<id>", or a notice's own number
    **_edges(S, "events.EventPageAsset", ("event.website_asset_removed", "replaced_asset_id")),
}
