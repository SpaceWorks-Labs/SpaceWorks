"""Reviewed JSON fields whose embedded reference semantics need declarations."""

from apps.tenant_migration.catalog_events_programme_json import JSON_FIELDS as PROGRAMME_JSON_FIELDS

from apps.tenant_migration.catalog_reimbursements import JSON_FIELDS as REIMBURSEMENT_JSON_FIELDS
from apps.tenant_migration.catalog_equipment_proposals import JSON_FIELDS as EQUIPMENT_JSON_FIELDS

JSON_REFERENCE_FIELDS = PROGRAMME_JSON_FIELDS | REIMBURSEMENT_JSON_FIELDS | EQUIPMENT_JSON_FIELDS | frozenset(
    {
        # Channel enum names carry no destination, endpoint or account identifiers.
        ("notifications.NotificationPreference", "channels"),
        # Event identifiers and boolean opt-outs contain no person or endpoint references.
        ("notifications.NotificationPreference", "event_overrides"),
        ("notifications.NotificationPreference", "quiet_hours"),
        ("apiclients.ApiClient", "scopes"),
        ("apiclients.ApiClient", "allowed_origins"),
        ("apiclients.ApiKeyRequest", "allowed_origins"),
        ("audit.AuditLog", "meta"),
        ("makerspaces.MakerspaceMembership", "witnessed_actor_snapshot"),
        ("makerspaces.MakerspaceMembership", "verified_actor_snapshot"),
        ("makerspaces.MakerspaceMembership", "activated_actor_snapshot"),
        ("makerspaces.MakerspaceMembership", "revoked_actor_snapshot"),
        # Allowlisted scalars only (devices.services_events.ALLOWED_DETAIL_KEYS); no
        # live reference of any kind.
        ("devices.DeviceEvent", "details"),
        ("bookings.BookableSpace", "custom_form"),
        # Booking pass geometry and four fixed field names; no identifiers or PII.
        ("bookings.BookableSpace", "pass_template"),
        ("bookings.Booking", "custom_answers"),
        # Reservation-status enum strings select recipients; no account references.
        ("bookings.BookingBroadcast", "statuses"),
        ("events.Event", "custom_form"),
        # Public tag strings are discovery labels, never model identifiers.
        ("events.Event", "tags"),
        # Curated venue scalars and layout enum strings/booleans, never model IDs.
        ("events.EventPage", "venue"),
        ("events.EventPage", "editorial_document"),
        ("events.EventPageRevision", "document"),
        ("makerspaces.MakerspacePublicPageRevision", "document"),
        # Organization revisions are deployment-only omitted models, outside
        # the tenant export JSON registry; their links use typed reference rows.
        ("events.EventPage", "section_order"),
        ("events.EventPage", "section_enabled"),
        ("events.EventPageSection", "options"),
        ("events.Event", "badge_template"),
        # Fixed layout scalars, never recipient identity. Artwork keys in issuance
        # snapshots are remapped separately by tenant_migration.object_fields.
        ("events.EventCertificateTemplateRevision", "parameters"),
        ("events.EventAttendanceCertificate", "layout_snapshot"),
        ("events.Event", "series_override_fields"),
        # Registration status enum labels filter recipients; no account identifiers.
        ("events.EventBroadcast", "statuses"),
        ("events.EventSeries", "custom_form"),
        ("events.EventFeedbackSurvey", "questions"),
        ("events.EventFeedbackSurvey", "answered_question_ids"),
        ("hardware_requests.PublicToolLoan", "asset_ids"),
        ("hardware_requests.PublicToolLoan", "qr_ids"),
        ("machines.Machine", "service_file_policy"),
        ("machines.Machine", "type_payload"),
        ("machines.MachineServiceRequest", "capability_payload"),
        ("machines.MachineType", "capability_config"),
        ("makerspaces.Makerspace", "cors_allowed_origins"),
        ("makerspaces.Makerspace", "website_embed_origins"),
        ("makerspaces.Makerspace", "enabled_modules"),
        ("makerspaces.Makerspace", "enabled_features"),
        ("makerspaces.Makerspace", "resource_limit_overrides"),
        ("makerspaces.Makerspace", "theme_config"),
        ("makerspaces.Makerspace", "branding_config"),
        ("makerspaces.Makerspace", "presence_preset_minutes"),
        # Validated integer hour offsets; no account or object identifiers.
        ("makerspaces.Makerspace", "booking_reminder_lead_hours"),
        ("makerspaces.Makerspace", "event_reminder_lead_hours"),
        ("makerspaces.MakerspaceLoanPolicy", "loan_reminder_offsets_hours"),
        # Strict weekday/date/time schema; no account or object references.
        ("makerspaces.Makerspace", "opening_hours"),
        ("makerspaces.MakerspaceRole", "granted_actions"),
        ("makerspaces.MakerspaceMembershipSettings", "application_schema"),
        ("makerspaces.MembershipRequest", "application_schema"),
        # Decision 975: allow-listed auto-approval conditions; a smart group / unit id of the SAME space, reset on import.
        ("makerspaces.MakerspaceMembershipSettings", "auto_approval_conditions"),
        # Renewal automation stores bounded integer day offsets in JSON lists.
        ("makerspaces.MembershipPlan", "reminder_days_before"),
        ("makerspaces.MembershipPlan", "reminder_days_after"),
        # Target plan id of the SAME space plus two bounded integers; reset on tenant import.
        ("makerspaces.MembershipPlan", "renew_into"),
        ("makerspaces.MemberProfile", "domains"),
        ("makerspaces.MemberProfile", "skills"),
        ("makerspaces.MemberProfile", "links"),
        ("makerspaces.MemberProject", "tags"),
        ("makerspaces.MemberProfile", "interests"),
        ("makerspaces.MemberProfile", "languages"),
        ("makerspaces.MemberProfile", "education"),
        ("makerspaces.MemberProject", "links"),
        # Bounded integer day offsets; no embedded account or object references.
        ("payments.MakerspaceBillingSettings", "reminder_days_before"),
        ("payments.MakerspaceBillingSettings", "account_codes"),
        ("payments.PaymentDocument", "issuer"),
        ("payments.PaymentDocument", "lines"),
        ("payments.PaymentDocument", "tax_breakdown"),
        ("payments.MakerspaceBillingSettings", "reminder_days_after"),
        # Policy figures, shares[].item and source facts, and the due id lists (moved_due_ids, due_ids),
        # remapped by semantic_finance.
        ("payments.RefundCase", "policy_snapshot"),
        ("tenant_migration.ExternalTenantReference", "snapshot"),
    }
)

JSON_REFERENCE_FIELDS |= frozenset({("integrations.WhatsAppTemplateBinding", "parameters"), ("integrations.MessagingConsent", "lifted_suppression_id"),
                                         ("integrations.ReminderRoutingSettings", "fallback_order")})

# Canonical notification runtime models (ChannelConfiguration, NotificationEnvelope,
# NotificationCutover, WhatsAppTemplate) are omitted from tenant artifacts, so their
# JSON payloads are never exported and need no reference declaration here; the
# guard compares this registry against JSON fields on EXPORTED models only.

# Release 2 L1: exact lowercase https framing origins, never identifiers (like website_embed_origins).
JSON_REFERENCE_FIELDS |= frozenset({("events.EventEmbedPolicy", "allowed_origins")})

# Release 2 L5: a charge's frozen tax policy (rates, GSTINs, figures); no references.
from .classification_r2_l5 import JSON_FIELDS as _R2_L5_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _R2_L5_JSON
# Release 2 S0: per-space security policy values (registry keys -> bools, ints, choices, CIDRs).
from .classification_login_security import JSON_REFERENCE_FIELDS as _S0_JSON_FIELDS  # noqa: E402
JSON_REFERENCE_FIELDS |= _S0_JSON_FIELDS

# Release 2 L15: frozen quotes and discount/waiver scopes (names, prices, rule ids only).
from .classification_r2_l15 import JSON_FIELDS as _R2_L15_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _R2_L15_JSON
from .classification_l12 import JSON_FIELDS as _L12_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _L12_JSON
from .classification_l23 import JSON_FIELDS as _L23_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _L23_JSON
from .classification_l16 import JSON_FIELDS as _L16_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _L16_JSON
from .classification_l3 import JSON_FIELDS as _L3_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _L3_JSON
from .classification_r2_l6 import JSON_FIELDS as _R2_L6_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _R2_L6_JSON
from .classification_r2_l18 import JSON_FIELDS as _R2_L18_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _R2_L18_JSON
from .classification_r2_l21a import JSON_FIELDS as _R2_L21A_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _R2_L21A_JSON
from .classification_hackmoney import JSON_FIELDS as _HACKMONEY_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _HACKMONEY_JSON
from .classification_r2_l22 import JSON_FIELDS as _R2_L22_JSON  # noqa: E402
JSON_REFERENCE_FIELDS |= _R2_L22_JSON

from apps.tenant_migration.catalog_booking_decision import JSON_FIELDS as BOOKING_DECISION_JSON
JSON_REFERENCE_FIELDS |= BOOKING_DECISION_JSON

from .classification_guest_passes import JSON_REFERENCE_FIELDS as GUEST_PASS_JSON
JSON_REFERENCE_FIELDS |= GUEST_PASS_JSON
