"""AuditLog metadata reference declarations for portable tenant archives."""

from .audit_references_meta_devices import DEVICE_AUDIT_EDGES
from .audit_references_meta_devices_7d import DEVICE_7D_AUDIT_EDGES
from .audit_references_meta_kiosk import KIOSK_AUDIT_EDGES
from .audit_references_meta_membership import MEMBERSHIP_AUDIT_EDGES
from .audit_references_meta_payments import PAYMENT_AUDIT_EDGES
from .audit_references_meta_phase5 import PHASE5_AUDIT_EDGES
from .audit_references_meta_reports import REPORT_SCHEDULE_AUDIT_EDGES
from .audit_references_meta_source_local import SOURCE_LOCAL_AUDIT_EDGES
from .audit_references_meta_core import CORE_AUDIT_META_REFERENCES, R, S, _add_references, _reference  # noqa: F401

_SOURCE_LOCAL_EDGES = SOURCE_LOCAL_AUDIT_EDGES

AUDIT_META_REFERENCES = dict(CORE_AUDIT_META_REFERENCES)

_add_references(AUDIT_META_REFERENCES, _reference(S, None, *_SOURCE_LOCAL_EDGES))
from .audit_references_meta_snapshots import SNAPSHOT_AUDIT_EDGES

_add_references(AUDIT_META_REFERENCES, SNAPSHOT_AUDIT_EDGES)
_add_references(AUDIT_META_REFERENCES, PHASE5_AUDIT_EDGES)
_add_references(AUDIT_META_REFERENCES, MEMBERSHIP_AUDIT_EDGES)
from .audit_references_guest_passes import EDGES as GUEST_PASS_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, GUEST_PASS_AUDIT_EDGES)
from .audit_references_l3b import EDGES as L3B_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, L3B_AUDIT_EDGES)
from .audit_references_r3_org_units import EDGES as R3_ORG_UNITS_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, R3_ORG_UNITS_AUDIT_EDGES)
from .audit_references_r4_groupings import EDGES as R4_GROUPINGS_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, R4_GROUPINGS_AUDIT_EDGES)
from .audit_references_showcase import EDGES as SHOWCASE_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, SHOWCASE_AUDIT_EDGES)
from .audit_references_comp4 import EDGES as COMP4_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, COMP4_AUDIT_EDGES)
from .audit_references_join_b import EDGES as JOIN_B_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, JOIN_B_AUDIT_EDGES)
from .audit_references_r3_org_b4 import EDGES as R3_ORG_B4_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, R3_ORG_B4_AUDIT_EDGES)
from .audit_references_r3_org_money import EDGES as R3_ORG_MONEY_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, R3_ORG_MONEY_AUDIT_EDGES)
from .audit_references_r0120 import EDGES as R0120_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, R0120_AUDIT_EDGES)
from .audit_references_cutout import EDGES as CUTOUT_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, CUTOUT_AUDIT_EDGES)
from .audit_references_studio import EDGES as STUDIO_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, STUDIO_AUDIT_EDGES)
_add_references(AUDIT_META_REFERENCES, KIOSK_AUDIT_EDGES)
_add_references(AUDIT_META_REFERENCES, PAYMENT_AUDIT_EDGES)
_add_references(AUDIT_META_REFERENCES, REPORT_SCHEDULE_AUDIT_EDGES)
_add_references(AUDIT_META_REFERENCES, DEVICE_AUDIT_EDGES)

from .audit_references_meta_7c import LABEL_AUDIT_EDGES

_add_references(AUDIT_META_REFERENCES, LABEL_AUDIT_EDGES)
_add_references(AUDIT_META_REFERENCES, DEVICE_7D_AUDIT_EDGES)

from .audit_references_meta_r2_l17 import SETTINGS_AUTHORITY_AUDIT_EDGES  # noqa: E402

_add_references(AUDIT_META_REFERENCES, SETTINGS_AUTHORITY_AUDIT_EDGES)

from .audit_references_meta_r2_l1 import PUBLIC_SURFACE_AUDIT_EDGES  # noqa: E402

_add_references(AUDIT_META_REFERENCES, PUBLIC_SURFACE_AUDIT_EDGES)

from .audit_references_meta_unified_accounts import UNIFIED_ACCOUNT_AUDIT_EDGES  # noqa: E402

_add_references(AUDIT_META_REFERENCES, UNIFIED_ACCOUNT_AUDIT_EDGES)

# Release-2 lanes L5, L15, L10, L12, U-C, L23, L16, L3, L8, L6, L18, L21a, L21b, L24 and L22 compose in audit_references_meta_r2.py.
from .audit_references_meta_r2 import lane_edges as _r2_lane_edges  # noqa: E402
_add_references(AUDIT_META_REFERENCES, _r2_lane_edges())
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "machines.MachineConsumable",
    ("machine_service.consumption_recorded", "consumptions[].machine_consumable_id"),
    accepts_legacy_source_id=True,
))
_add_references(AUDIT_META_REFERENCES, _reference(
    S, None,
    ("event.stage_form.draft_bound", "creation_operation_id"),
))
from .audit_references_wrapped import EDGES as WRAPPED_AUDIT_EDGES  # noqa: E402
_add_references(AUDIT_META_REFERENCES, WRAPPED_AUDIT_EDGES)

_add_references(AUDIT_META_REFERENCES, _reference(
    R, "events.Event",
    ("card_design.badge_restarted", "event_id"),
    ("card_design.event_reconcile_failed", "event_id"),
    ("event.reimbursement.deadline_failed", "event_id"),
    ("event.reimbursement.deadline_deferred", "event_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "card_designs.CardDesign", ("card_design.badge_restarted", "design_id"),
    ("card_design.event_reconcile_failed", "design_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "payments.Payment", ("machine_service.quote_checkout_close_failed", "payment_id"),
    ("membership.paid_admission_refused", "payment_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "events.EventRegistration",
    ("event.stage_form.draft_bound", "registration_id"),
    ("presence.event_attendance_failed", "registration_id"),
    ("event.ticket_personal_data_cleared", "registration_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "hardware_requests.RequesterAccountability", ("item.missing", "accountability_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "event_reimbursements.GrantAward", ("event.reimbursement.claim_clock_resumed", "award_ids"),
))
# Wallet passes and push devices never travel; these calls build their meta, so the scan cannot see the ids.
_add_references(AUDIT_META_REFERENCES, _reference(
    S, "card_designs.WalletPass",
    ("wallet_pass.device_registered", "pass_id"),
    ("wallet_pass.device_unregistered", "pass_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    S, "integrations.PushDevice", ("push.device_registered", "replaced_device_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "payments.Payment", ("machine_service.run_free", "payment_id"),
))
# A platform alert names another space of the source server.
_add_references(AUDIT_META_REFERENCES, _reference(
    S, "makerspaces.Makerspace",
    ("operations.failure_opened", "about_space_id"),
    ("operations.failure_alerted", "about_space_id"),
))
# The call that writes this row deletes the line, so there is nothing to point at after a move.
_add_references(AUDIT_META_REFERENCES, _reference(
    S, "operations.StocktakeLine", ("stocktake.line_removed", "line_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "events.HackathonApplication", ("event.stage_form.draft_bound", "application_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "events.StageFormResponse", ("event.stage_form.draft_bound", "response_id"),
))
_add_references(AUDIT_META_REFERENCES, _reference(
    R, "makerspaces.MakerspaceMembership", ("staff_card.roles_sync_failed", "membership_id"),
))

# line-migration-01-r2 F1: id paths of the audit calls pinned in audit_reference_unresolved.json.
from .audit_references_unresolved_core import EDGES as UNRESOLVED_CORE_AUDIT_EDGES  # noqa: E402
from .audit_references_unresolved_events import EDGES as UNRESOLVED_EVENT_AUDIT_EDGES  # noqa: E402

_add_references(AUDIT_META_REFERENCES, UNRESOLVED_CORE_AUDIT_EDGES)
_add_references(AUDIT_META_REFERENCES, UNRESOLVED_EVENT_AUDIT_EDGES)
