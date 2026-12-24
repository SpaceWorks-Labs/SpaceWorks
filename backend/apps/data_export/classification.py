"""Literal model classification: what a tenant export includes, references and omits.

The field names are deliberately literal.  Building this from ``_meta`` would make a new
database column export itself before a security review could classify it.
"""

from .types import Exported, NotTenantData, OmittedModel
from .classification_7c import LABEL_EXPORTED_MODEL_FIELDS
from .classification_7b import PRINTER_EXPORTED_MODEL_FIELDS
from .classification_devices import DEVICE_EXPORTED_MODEL_FIELDS, DEVICE_OMITTED_MODELS
from .classification_domain import EXPORTED_MODEL_FIELDS as _DOMAIN_EXPORTED_MODEL_FIELDS
from .classification_platform import GLOBAL_MODELS
from .classification_platform import OMITTED_MODELS as _PLATFORM_OMITTED_MODELS
from .classification_modules import EXPORTED_MODEL_FIELDS as _MODULE_FIELDS
from .classification_w7_events import extend_event_export_fields
from .classification_wp3 import WP3_EXPORTED_FIELDS, WP3_OMITTED_MODELS
from .classification_wp4 import exported_fields, OMITTED_MODELS as WP4_OMITTED
from apps.tenant_migration.catalog_notifications_contract import OMITTED_MODELS as NOTIFICATION_OMITTED

EXPORTED_MODEL_FIELDS = {
    **_DOMAIN_EXPORTED_MODEL_FIELDS,
    **DEVICE_EXPORTED_MODEL_FIELDS,
    **PRINTER_EXPORTED_MODEL_FIELDS,
    **LABEL_EXPORTED_MODEL_FIELDS,
    **_MODULE_FIELDS,
    **WP3_EXPORTED_FIELDS,
}
extend_event_export_fields(EXPORTED_MODEL_FIELDS)
from .classification_loan_context import FIELDS as LOAN_CONTEXT_FIELDS
EXPORTED_MODEL_FIELDS.update(LOAN_CONTEXT_FIELDS)
from .classification_equipment_proposals import FIELDS as EQUIPMENT_PROPOSAL_FIELDS
EXPORTED_MODEL_FIELDS.update(EQUIPMENT_PROPOSAL_FIELDS)
from .classification_guest_passes import FIELDS as GUEST_PASS_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(GUEST_PASS_FIELDS)
from .classification_r3_org_units import FIELDS as R3_ORG_UNIT_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(R3_ORG_UNIT_FIELDS)
from .classification_r4_groupings import FIELDS as R4_GROUPINGS_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(R4_GROUPINGS_FIELDS)
from .classification_showcase import FIELDS as SHOWCASE_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(SHOWCASE_FIELDS)
from .classification_member_answers import FIELDS as MEMBER_ANSWERS_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(MEMBER_ANSWERS_FIELDS)
from .classification_r3_org_b4 import FIELDS as R3_ORG_B4_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(R3_ORG_B4_FIELDS)
from .classification_studio import FIELDS as STUDIO_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(STUDIO_FIELDS)
from .classification_l3b import EXPORTED_FIELDS as L3B_FIELDS, OMITTED_MODELS as L3B_OMITTED  # noqa: E402
EXPORTED_MODEL_FIELDS.update(L3B_FIELDS)
from .classification_comp4 import FIELDS as COMP4_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(COMP4_FIELDS)
from .classification_join_b import FIELDS as JOIN_B_FIELDS  # noqa: E402
EXPORTED_MODEL_FIELDS.update(JOIN_B_FIELDS)
EXPORTED_MODEL_FIELDS["makerspaces.Makerspace"] += " loan_context_generations"
from apps.tenant_migration.catalog_broadcasts import EXPORTED_FIELDS as BROADCAST_FIELDS
EXPORTED_MODEL_FIELDS.update(BROADCAST_FIELDS)
from apps.tenant_migration.catalog_website import EXPORTED_FIELDS as WEBSITE_FIELDS
EXPORTED_MODEL_FIELDS.update(WEBSITE_FIELDS)
EXPORTED_MODEL_FIELDS["makerspaces.Makerspace"] += " website_embed_origins"
EXPORTED_MODEL_FIELDS["events.Event"] += " show_registration_count organization_admission_blocked"
EXPORTED_MODEL_FIELDS["events.EventSeries"] += " organization_admission_blocked"
EXPORTED_MODEL_FIELDS["events.EventRegistration"] += " cancelled_at status_before_cancel waitlist_position_at"
EXPORTED_MODEL_FIELDS["makerspaces.Makerspace"] += " event_default_registration_audience"
EXPORTED_MODEL_FIELDS["bookings.Booking"] += " calendar_sequence calendar_updated_at cancelled_at status_before_cancel checkin_token arrived_at"
EXPORTED_MODEL_FIELDS["bookings.BookingCheckInEvent"] = "id booking actor action source recorded_at"
from apps.tenant_migration.catalog_p2_bookings import EXPORTED_FIELDS as P2_BOOKING_FIELDS, BOOKING_EXTRA_FIELDS
EXPORTED_MODEL_FIELDS.update(P2_BOOKING_FIELDS)
EXPORTED_MODEL_FIELDS["bookings.Booking"] += " " + " ".join(sorted(BOOKING_EXTRA_FIELDS))
EXPORTED_MODEL_FIELDS["notifications.MemberNotificationPreference"] += " daily_digest"
EXPORTED_MODEL_FIELDS["notifications.NotificationPreference"] = "id makerspace user category channels email_fallback event_overrides quiet_hours updated_at"
from .classification_r2_l1 import extend as extend_r2_l1
extend_r2_l1(EXPORTED_MODEL_FIELDS)
from .classification_r2_l5 import extend as extend_r2_l5  # noqa: E402
extend_r2_l5(EXPORTED_MODEL_FIELDS)
from .classification_r2_l15 import extend as extend_r2_l15  # noqa: E402
extend_r2_l15(EXPORTED_MODEL_FIELDS)
from .classification_r2_l26 import extend as extend_r2_l26  # noqa: E402
extend_r2_l26(EXPORTED_MODEL_FIELDS)
from .classification_r2_l9 import extend as extend_r2_l9  # noqa: E402
extend_r2_l9(EXPORTED_MODEL_FIELDS)
from .classification_o_b6 import extend as extend_o_b6  # noqa: E402
extend_o_b6(EXPORTED_MODEL_FIELDS)
from .classification_o_b2 import extend as extend_o_b2  # noqa: E402
extend_o_b2(EXPORTED_MODEL_FIELDS)
from .classification_e_b8 import extend as extend_e_b8  # noqa: E402
extend_e_b8(EXPORTED_MODEL_FIELDS)
from .classification_join_order import extend as extend_join_order  # noqa: E402  (decision 975)
extend_join_order(EXPORTED_MODEL_FIELDS)
EXPORTED_MODEL_FIELDS = exported_fields(EXPORTED_MODEL_FIELDS)
OMITTED_MODELS = {
    **NOTIFICATION_OMITTED,
    "bookings.BookingSpaceStaffGrant": "Resource authority is reissued on the target; never portable.",
    "bookings.BookingSpaceStaffGrantInvite": "Deployment-local single-use credential; never portable.",
    "makerspaces.GuestPassInvite": "An address typed for one day, deleted when the day ends; the passes travel.",
    "events.EventStaffGrant": "Event-scoped authority is reissued on the target; never portable.",
    "events.EventStaffGrantInvite": "Deployment-local single-use credential; never portable.",
    **_PLATFORM_OMITTED_MODELS, **DEVICE_OMITTED_MODELS,
    **WP3_OMITTED_MODELS, **WP4_OMITTED,
}
from apps.tenant_migration.catalog_profiles import (
    EXPORTED_FIELDS as PROFILE_EXPORTED_FIELDS, PROFILE_FIELDS, PROJECT_FIELDS,
    OMITTED_MODELS as PROFILE_OMITTED_MODELS,
)
EXPORTED_MODEL_FIELDS.update(PROFILE_EXPORTED_FIELDS)
EXPORTED_MODEL_FIELDS["makerspaces.MemberProfile"] += " " + PROFILE_FIELDS
EXPORTED_MODEL_FIELDS["makerspaces.MemberProject"] += " " + PROJECT_FIELDS
OMITTED_MODELS.update(PROFILE_OMITTED_MODELS)
OMITTED_MODELS.update(L3B_OMITTED)
from apps.tenant_migration.catalog_p2_events import OMITTED_MODELS as P2_EVENT_OMITTED
OMITTED_MODELS.update(P2_EVENT_OMITTED)
from apps.tenant_migration.catalog_p2_presence import classify as classify_presence
classify_presence(EXPORTED_MODEL_FIELDS)
from apps.tenant_migration.catalog_p2_presence import OMITTED_MODELS as PRESENCE_OMITTED  # noqa: E402
OMITTED_MODELS.update(PRESENCE_OMITTED)
from .classification_m1f1 import EXPORTED_FIELDS as M1F1_FIELDS, FIELD_ADDITIONS as M1F1_ADDITIONS, OMITTED_MODELS as M1F1_OMITTED
EXPORTED_MODEL_FIELDS.update(M1F1_FIELDS)
for _label, _fields in M1F1_ADDITIONS.items():
    EXPORTED_MODEL_FIELDS[_label] += " " + _fields
OMITTED_MODELS.update(M1F1_OMITTED)
from .classification_l12 import extend as extend_l12, OMITTED_MODELS as L12_OMITTED  # noqa: E402
extend_l12(EXPORTED_MODEL_FIELDS)
OMITTED_MODELS.update(L12_OMITTED)
from .classification_l23 import extend as extend_l23, OMITTED_MODELS as L23_OMITTED  # noqa: E402
extend_l23(EXPORTED_MODEL_FIELDS)
OMITTED_MODELS.update(L23_OMITTED)
# Release 0.12.0 lane L3a: induction links, guest certifications, supervised sessions, incidents.
from .classification_l3a import extend as extend_l3a  # noqa: E402
extend_l3a(EXPORTED_MODEL_FIELDS)
from .classification_l16 import extend as extend_l16, OMITTED_MODELS as L16_OMITTED  # noqa: E402
extend_l16(EXPORTED_MODEL_FIELDS)
OMITTED_MODELS.update(L16_OMITTED)
from .classification_l3 import extend as extend_l3, OMITTED_MODELS as L3_OMITTED  # noqa: E402
extend_l3(EXPORTED_MODEL_FIELDS)
OMITTED_MODELS.update(L3_OMITTED)
from .classification_r2_l6 import extend as extend_r2_l6  # noqa: E402
extend_r2_l6(EXPORTED_MODEL_FIELDS)
from .classification_r2_l18 import extend as extend_r2_l18, OMITTED_MODELS as R2_L18_OMITTED  # noqa: E402
extend_r2_l18(EXPORTED_MODEL_FIELDS)
OMITTED_MODELS.update(R2_L18_OMITTED)
from .classification_r2_l22 import extend as extend_r2_l22  # noqa: E402
extend_r2_l22(EXPORTED_MODEL_FIELDS)
from .classification_hackmoney import extend as extend_hackmoney  # noqa: E402
extend_hackmoney(EXPORTED_MODEL_FIELDS)
from .classification_messaging import EXPORTED_FIELDS as MESSAGING_FIELDS, OMITTED_MODELS as MESSAGING_OMITTED
EXPORTED_MODEL_FIELDS.update(MESSAGING_FIELDS)
OMITTED_MODELS.update(MESSAGING_OMITTED)
from apps.tenant_migration.catalog_public_pages import EXPORTED_FIELDS as PAGE_FIELDS, OMITTED_MODELS as PAGE_OMITTED
EXPORTED_MODEL_FIELDS.update(PAGE_FIELDS)
OMITTED_MODELS.update(PAGE_OMITTED)
EXPORTED_MODELS = frozenset(EXPORTED_MODEL_FIELDS)

OMITTED_MODELS["integrations.DocumentEmailIntent"] = (
    "Deployment-local document email reservation state; never portable dispatch permission."
)
from apps.tenant_migration.catalog_events_programme import (
    EXPORTED_FIELDS as PROGRAMME_FIELDS, EXTRA_FIELDS as PROGRAMME_EXTRA,
    OMITTED_MODELS as PROGRAMME_OMITTED,
)
EXPORTED_MODEL_FIELDS.update(PROGRAMME_FIELDS)
for _label, _names in PROGRAMME_EXTRA.items():
    EXPORTED_MODEL_FIELDS[_label] += " " + _names
OMITTED_MODELS.update(PROGRAMME_OMITTED)
from apps.tenant_migration.catalog_reimbursements import (
    OMITTED_MODELS as REIMBURSEMENT_OMITTED, EXTRA_FIELDS as REIMBURSEMENT_EXTRA,
    EXPORTED_FIELDS as REIMBURSEMENT_FIELDS,
)
EXPORTED_MODEL_FIELDS.update(REIMBURSEMENT_FIELDS)
OMITTED_MODELS.update(REIMBURSEMENT_OMITTED)
for _label, _names in REIMBURSEMENT_EXTRA.items():
    EXPORTED_MODEL_FIELDS[_label] += " " + _names
from .classification_security import OMITTED_MODELS as SECURITY_OMITTED
OMITTED_MODELS.update(SECURITY_OMITTED)
from .classification_r2_l2 import OMITTED_MODELS as R2_L2_OMITTED, EXTRA_FIELDS as R2_L2_EXTRA  # noqa: E402
OMITTED_MODELS.update(R2_L2_OMITTED)
from .classification_r2_l5 import OMITTED_MODELS as R2_L5_OMITTED  # noqa: E402
OMITTED_MODELS.update(R2_L5_OMITTED)
for _label, _names in R2_L2_EXTRA.items():
    EXPORTED_MODEL_FIELDS[_label] += " " + _names
from .classification_unified_accounts import OMITTED_MODELS as UA1_OMITTED, EXTRA_FIELDS as UA1_EXTRA  # noqa: E402
OMITTED_MODELS.update(UA1_OMITTED)
from .classification_account_profile import OMITTED_MODELS as ACCOUNT_PROFILE_OMITTED  # noqa: E402
OMITTED_MODELS.update(ACCOUNT_PROFILE_OMITTED)
for _label, _names in UA1_EXTRA.items():
    EXPORTED_MODEL_FIELDS[_label] += " " + _names
from .classification_r2_l4 import (
    EXPORTED_FIELDS as R2_L4_FIELDS, FIELD_ADDITIONS as R2_L4_ADDITIONS, OMITTED_MODELS as R2_L4_OMITTED,
)
EXPORTED_MODEL_FIELDS.update(R2_L4_FIELDS)
for _label, _names in R2_L4_ADDITIONS.items():
    EXPORTED_MODEL_FIELDS[_label] += " " + _names
OMITTED_MODELS.update(R2_L4_OMITTED)
from .classification_login_security import OMITTED_MODELS as S0_OMITTED, EXPORTED_FIELDS as S0_FIELDS  # noqa: E402
OMITTED_MODELS.update(S0_OMITTED)
EXPORTED_MODEL_FIELDS.update(S0_FIELDS)
from .classification_r2_l10 import OMITTED_MODELS as R2_L10_OMITTED  # noqa: E402
OMITTED_MODELS.update(R2_L10_OMITTED)
from .classification_adapter import OMITTED_MODELS as ADAPTER_OMITTED, EXPORTED_FIELDS as ADAPTER_FIELDS  # noqa: E402
OMITTED_MODELS.update(ADAPTER_OMITTED)
EXPORTED_MODEL_FIELDS.update(ADAPTER_FIELDS)
from .classification_r2_l11 import OMITTED_MODELS as R2_L11_OMITTED  # noqa: E402
OMITTED_MODELS.update(R2_L11_OMITTED)
from .classification_r2_l8 import OMITTED_MODELS as R2_L8_OMITTED  # noqa: E402
OMITTED_MODELS.update(R2_L8_OMITTED)
# Lane L21a last: its column additions extend programme and reimbursement models added above.
from .classification_r2_l21a import extend as extend_r2_l21a  # noqa: E402
extend_r2_l21a(EXPORTED_MODEL_FIELDS)
from .classification_r3_events_badges import extend as extend_r3_events_badges  # noqa: E402  (parity E-B2)
extend_r3_events_badges(EXPORTED_MODEL_FIELDS)
from .classification_r2_l25 import OMITTED_MODELS as R2_L25_OMITTED  # noqa: E402
OMITTED_MODELS.update(R2_L25_OMITTED)
# Lane r2-submit-content (G11): which submission earns travel money.
EXPORTED_MODEL_FIELDS["event_reimbursements.ReimbursementProgramme"] += " required_submission required_submission_stage"
from .classification_r2_superadmin import OMITTED_MODELS as R2_SUPERADMIN_OMITTED  # noqa: E402
OMITTED_MODELS.update(R2_SUPERADMIN_OMITTED)
from .classification_e_b8 import OMITTED_MODELS as E_B8_OMITTED  # noqa: E402  (parity E-B8)
OMITTED_MODELS.update(E_B8_OMITTED)
from .classification_booking_decision import FIELDS as BOOKING_DECISION_FIELDS
EXPORTED_MODEL_FIELDS.update(BOOKING_DECISION_FIELDS)
# Retained operational and financial history from the fork parity integration.
for _label, _fields in {
    "bookings.BookableSpace": "clone_key_fingerprint clone_payload_fingerprint",
    "card_designs.CardDesign": "event_reconcile_due_at",
    "devices.ShelfCheck": "submission_key",
    "events.EventVenueFee": "charge_attempts last_charge_error charge_retry_blocked",
    "machines.Machine": "required_quiz",
    "machines.MachineUsageEntry": "price",
    "maintenance.MaintenanceLogDocument": "original_filename content_type",
    "payments.LedgerEntry": "event_id_snapshot",
    "payments.Payment": "event_id_snapshot programme_generation",
    "payments.Refund": "request_key_hash dispatch_requested dispatch_attempted_at first_sent_at last_sent_at not_found_at",
    "procurement.ToBuyItem": "estimated_currency actual_currency",
    "procurement.ToBuyReceipt": "size_bytes",
    "event_reimbursements.ReimbursementProgramme": "clock_paused_at",
}.items():
    EXPORTED_MODEL_FIELDS[_label] += " " + _fields
EXPORTED_MODELS = frozenset(EXPORTED_MODEL_FIELDS)

NOT_TENANT_MODELS = {
    label: NotTenantData(reason) for label, reason in OMITTED_MODELS.items()
}
MODELS = {
    **{label: Exported() for label in EXPORTED_MODELS},
    **GLOBAL_MODELS,
    **{label: OmittedModel(value.reason) for label, value in NOT_TENANT_MODELS.items()},
}
