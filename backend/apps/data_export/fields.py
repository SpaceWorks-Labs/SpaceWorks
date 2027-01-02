"""Per-fidelity field dispositions built from the literal schema snapshot."""

from django.apps import apps

from .models import EXPORTED_MODEL_FIELDS
from .types import Emitted, Fidelity, Omitted, Redacted, Remapped, Transformed

USER_PROJECTIONS = {
    # Phase 8 i18n: the locale preference is an exported, non-PII account setting.
    Fidelity.REDACTED: frozenset({"id", "username", "preferred_locale"}),
    Fidelity.PORTABLE: frozenset(
        {
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "display_name",
            "phone",
            "date_joined",
            # person | platform | staff (an inert merged shell, PII-free; its survivor
            # travels in global/user-aliases.json). No staff tenant since one account per
            # person: staff roles are staff-track memberships in the roster.
            "account_kind",
            "access_status",
            "restriction_reason",
            "is_active",
            "preferred_locale",
        }
    ),
}

ALWAYS_OMITTED = {
    ("bookings.BookableSpace", "clone_key_fingerprint"): "Clone replay state belongs to the source deployment.",
    ("bookings.BookableSpace", "clone_payload_fingerprint"): "Clone replay state belongs to the source deployment.",
    ("card_designs.CardDesign", "event_reconcile_due_at"): "Source card reconciliation schedule.",
    ("devices.ShelfCheck", "submission_key"): "Device submission replay state belongs to the source deployment.",
    ("payments.Refund", "request_key_hash"): "Source refund command replay state.",
    ("payments.Refund", "dispatch_requested"): "Source gateway refund dispatch coordination.",
    ("payments.Refund", "dispatch_attempted_at"): "Source gateway refund dispatch attempt timestamp.",
    ("payments.Refund", "first_sent_at"): "Source gateway refund dispatch coordination.",
    ("payments.Refund", "last_sent_at"): "Source gateway refund dispatch coordination.",
    ("payments.Refund", "not_found_at"): "Source gateway refund dispatch coordination.",
    ("hardware_requests.HardwareRequest", "return_reminder_retry_at"): "Source retry schedule; the target schedules its own reminders.",
    ("operations.StockTransfer", "idempotency_key_hash"): "Replay state belongs to the source deployment.",
    ("operations.StockTransfer", "request_fingerprint"): "Replay state belongs to the source deployment.",
    ("payments.DonationPledge", "idempotency_key"): "Replay state belongs to the source deployment.",
    ("payments.DonationPledge", "request_fingerprint"): "Replay state belongs to the source deployment.",
    ("hardware_requests.HardwareRequest", "submission_key_fingerprint"): "Replay state belongs to the source deployment.",
    ("hardware_requests.HardwareRequest", "submission_payload_fingerprint"): "Replay state belongs to the source deployment.",
    ("hardware_requests.ReturnEvent", "direct_operation_key"): "Replay state belongs to the source deployment.",
    ("hardware_requests.ReturnEvent", "direct_operation_digest"): "Replay state belongs to the source deployment.",
    ("forms_quiz.QuizAttempt", "operation_id"): "Replay state belongs to the source deployment.",
    ("forms_quiz.QuizAttempt", "operation_digest"): "Replay state belongs to the source deployment.",
    ("makerspaces.Makerspace", "loan_context_generations"): "Internal concurrency token; destination creates fresh generations.",
    ("makerspaces.Makerspace", "email_provider"): "Reconfigure transport on target.",
    ("makerspaces.Makerspace", "email_provider_config"): "Encrypted transport credentials.",
    ("bookings.Booking", "checkin_token"): "Source arrival bearer credential; target issues a fresh one.",
    ("bookings.BookingBroadcastDelivery", "outbox"): "Source-local send authority never travels.",
    ("events.EventBroadcastDelivery", "outbox"): "Source-local send authority never travels.",
    ("devices.DeviceCommand", "lease_token_digest"): "Deployment-local command delivery credential.",
    # Trigger-maintained full-text vectors: derived from exported columns and rebuilt by
    # the search trigger on the target, so they never travel (apps/inventory/search.py).
    ("inventory.InventoryProduct", "search_vector"): "Derived search vector, rebuilt by trigger.",
    ("machines.Machine", "search_vector"): "Derived search vector, rebuilt by trigger.",
    ("events.Event", "search_vector"): "Derived search vector, rebuilt by trigger.",
    ("apiclients.ApiClient", "client_id"): "A rebuild issues a fresh client identifier.",
    ("apiclients.ApiClient", "secret_encrypted"): "API client credential.",
    ("apiclients.ApiClient", "previous_secret_encrypted"): (
        "API client credential retained for the rotation grace window."
    ),
    ("apiclients.ApiClient", "import_provenance_digest"): (
        "Target-deployment Lane D issuance provenance."
    ),
    ("apiclients.ApiClient", "credential_delivered_at"): (
        "Target-host one-time credential delivery state."
    ),
    ("audit.AuditLog", "event_uuid"): "Source-deployment audit integrity identity.",
    ("audit.AuditLog", "row_mac"): "Source-deployment audit integrity evidence.",
    # A device key proves possession on ONE deployment; elsewhere it must be re-proven,
    # so the key travels nowhere and an imported device arrives pending (phase 7a).
    ("devices.Device", "public_key"): "Deployment-local device key; re-enroll on the target.",
    ("devices.Device", "key_fingerprint"): "Deployment-unique device key identity.",
    ("bookings.BookableSpace", "public_token"): "Source bearer/status token.",
    ("bookings.Booking", "public_token"): "Source bearer/status token.",
    ("events.Event", "public_token"): "Source bearer/status token.",
    ("events.EventSeries", "public_token"): "Source bearer/status token.",
    ("events.EventRegistration", "checkin_token"): "Source check-in bearer token.",
    ("events.EventRegistration", "email_exact_hash"): "Deployment-local blind index.",
    ("events.EventRegistration", "email_hash_generation"): "Deployment-local key generation.",
    ("makerspaces.Station", "created_by"): (
        "Deployment-local Station provisioning provenance."
    ),
    ("evidence.EvidenceObjectRetentionState", "claim_token"): (
        "Transient object-expiry claim credential."
    ),
    ("events.EventCollaborator", "source_series_collaboration"): (
        "Projection provenance is rebuilt from the canonical series collaboration."
    ),
    ("hardware_requests.HardwareRequest", "public_token"): "Source bearer/status token.",
    ("integrations.NotificationDestination", "webhook_url"): "Encrypted webhook credential.",
    ("integrations.NotificationDestination", "signing_secret"): "Encrypted webhook signing secret.",
    ("machines.Machine", "camera_feed_url"): "May embed camera credentials.",
    ("machines.Machine", "legacy_print_printer_id"): "Retired cutover provenance.",
    ("machines.MachineConsumableAdjustment", "legacy_filament_adjustment_id"): "Retired cutover provenance.",
    ("machines.MachineConsumablePool", "legacy_filament_spool_id"): "Retired cutover provenance.",
    ("machines.MachineServiceRequest", "public_token"): "Source bearer/status token.",
    ("machines.MachineServiceRequest", "submission_key_fingerprint"): "Source member submission replay state.",
    ("machines.MachineServiceRequest", "submission_payload_fingerprint"): "Source member submission replay state.",
    ("machines.MachineServiceRequest", "legacy_print_request_id"): "Retired cutover provenance.",
    ("machines.MachineUsageEntry", "legacy_manual_print_log_id"): "Retired cutover provenance.",
    ("machines.ServiceQueue", "legacy_print_bucket_id"): "Retired cutover provenance.",
    ("machines.ServiceRequestFile", "legacy_print_request_file_id"): "Retired cutover provenance.",
    ("makerspaces.Makerspace", "domain_verification_token"): "Source routing challenge.",
    # Whether a tenant may serve traffic is decided by the deployment it lives on, and a
    # mid-import or aborted source state must never be able to describe the target.
    ("makerspaces.Makerspace", "lifecycle_state"): "Target-owned deployment lifecycle state.",
    ("makerspaces.Makerspace", "public_api_key"): "Source publishable tenant credential.",
    ("makerspaces.Makerspace", "telegram_bot_token"): "Encrypted integration credential.",
    ("makerspaces.Makerspace", "smtp_password"): "Encrypted integration credential.",
    ("makerspaces.Makerspace", "slack_webhook_url"): "Encrypted integration credential.",
    ("makerspaces.Makerspace", "mattermost_webhook_url"): "Encrypted integration credential.",
    ("makerspaces.Makerspace", "discord_webhook_url"): "Encrypted integration credential.",
    ("payments.MakerspacePaymentSettings", "stripe_publishable_key"): "Source payment credential.",
    ("payments.MakerspacePaymentSettings", "stripe_secret_key"): "Source payment credential.",
    ("payments.MakerspacePaymentSettings", "stripe_webhook_secret"): "Source payment credential.",
    ("payments.MakerspacePaymentSettings", "connect_account_id"): "Source provider account binding.",
    ("payments.MakerspacePaymentSettings", "razorpay_key_id"): "Source payment credential.",
    ("payments.MakerspacePaymentSettings", "razorpay_key_secret"): "Source payment credential.",
    ("payments.MakerspacePaymentSettings", "razorpay_webhook_secret"): "Source payment credential.",
    ("payments.Payment", "external_order_id"): "Source provider identifier.",
    ("payments.Payment", "external_payment_id"): "Source provider identifier.",
    ("payments.Refund", "external_refund_id"): "Source provider identifier.",
    ("payments.Payment", "checkout_url"): "Source checkout bearer URL.",
    ("payments.Payment", "stripe_connected_account_id"): "Source provider account binding.",
    ("payments.Payment", "stripe_checkout_session_id"): "Source provider session identifier.",
    ("payments.Payment", "stripe_checkout_url"): "Source checkout bearer URL.",
    ("payments.Payment", "stripe_checkout_session_expired_at"): "Source checkout session state.",
    ("payments.Payment", "stripe_payment_intent_id"): "Source provider identifier.",
}
from .classification_r2_l1 import ALWAYS_OMITTED as _R2_L1_OMITTED  # noqa: E402
ALWAYS_OMITTED.update(_R2_L1_OMITTED)
from .classification_r2_l6 import ALWAYS_OMITTED as _R2_L6_OMITTED  # noqa: E402
ALWAYS_OMITTED.update(_R2_L6_OMITTED)
from .classification_r2_l18 import ALWAYS_OMITTED as _R2_L18_OMITTED  # noqa: E402
ALWAYS_OMITTED.update(_R2_L18_OMITTED)
from .classification_r2_l22 import ALWAYS_OMITTED as _R2_L22_OMITTED  # noqa: E402
ALWAYS_OMITTED.update(_R2_L22_OMITTED)

FIVE_CONFIG_FIELDS = {
    ("makerspaces.Makerspace", "branding_config"),
    ("machines.MachineType", "capability_config"),
    ("machines.Machine", "type_payload"),
    ("machines.Machine", "service_file_policy"),
    ("machines.MachineServiceRequest", "capability_payload"),
}

CUSTOM_ANSWERS = {
    ("makerspaces.MembershipRequest", "application_answers"),
    ("bookings.Booking", "custom_answers"),
    ("events.EventRegistration", "custom_answers"),
}

from .classification_member_answers import CUSTOM_ANSWER_FIELDS as _MEMBER_ANSWER_FIELDS  # noqa: E402
CUSTOM_ANSWERS |= _MEMBER_ANSWER_FIELDS
from .classification_join_b import CUSTOM_ANSWER_FIELDS as _JOIN_B_ANSWER_FIELDS  # noqa: E402
CUSTOM_ANSWERS |= _JOIN_B_ANSWER_FIELDS

EXTERNAL_REFERENCE_SNAPSHOTS = {
    ("tenant_migration.ExternalTenantReference", "snapshot"),
}

EXTERNAL_REFERENCES = {
    ("events.EventSeriesCollaborator", "series"),
    ("events.EventSeriesCollaborator", "makerspace"),
    ("events.EventCollaborator", "event"),
    # Both directions of a collaboration are exported (the predicate matches on
    # `event__makerspace` OR `makerspace`), and each direction has a different foreign
    # side: an inbound collaboration's `event` belongs to the other space, while a
    # HOSTED event's collaborator `makerspace` does. Listing only `event` left the
    # hosted case emitting a live foreign makerspace id, which is the same defect this
    # set exists to prevent.
    ("events.EventCollaborator", "makerspace"),
    ("events.EventRegistration", "registered_via_makerspace"),
    ("events.EventRegistration", "payment_via_makerspace"),
    ("operations.StockTransfer", "source_container"),
    ("operations.StockTransfer", "destination_container"),
    ("operations.StockTransfer", "source_makerspace"),
    ("operations.StockTransfer", "destination_makerspace"),
    ("payments.Payment", "via_makerspace"),
}

SAFE_TRANSFORMS = {
    ("makerspaces.Makerspace", "map_url"): "Strip userinfo, query and fragment.",
    ("makerspaces.Makerspace", "theme_config"): "Emit the reviewed display-key projection.",
    ("procurement.ToBuyItem", "link"): "Strip userinfo, query and fragment.",
}

PORTABLE_ONLY_PII = {
    ("payments.DonorTaxDetail", "pan"),
    ("payments.EventPayeeRevision", "details"),
    ("payments.EventPayoutObligationRevision", "cancellation_note"),
    ("payments.EventPayoutObligationRevision", "decision_summary"),
    ("events.HackathonPrizeClaim", "details"),
    ("events.HackathonPrizeClaim", "pan"),
}


def _field_disposition(fidelity: Fidelity, label: str, field_name: str):
    pair = (label, field_name)
    if fidelity is Fidelity.REDACTED and pair in PORTABLE_ONLY_PII:
        return Omitted("Required-encrypted PII is omitted from readable exports.")
    if pair == ("makerspaces.GuestPass", "issuing_intent") and fidelity is Fidelity.REDACTED:
        return Omitted("Private issuing intent is retained only for portable replay.")
    if label == "events.EventBookingDecision" and field_name in {"intent", "operation_id", "generation"} and fidelity is Fidelity.REDACTED:
        return Redacted("decision_private_redacted")
    if pair in ALWAYS_OMITTED:
        return Omitted(ALWAYS_OMITTED[pair])
    from .fields_events_programme import PRIVATE_FIELDS
    if pair in {("inventory.EquipmentProposalReceipt", "operation_id"), ("inventory.EquipmentProposalReceipt", "payload_sha256"), ("inventory.EquipmentProposalReceipt", "intent_snapshot"), ("inventory.EquipmentConsumableUseReceipt", "operation_id"), ("inventory.EquipmentConsumableUseReceipt", "payload_sha256"), ("inventory.EquipmentConsumableUseReceipt", "intent_snapshot"), ("events.EventConsumablePlanContext", "event"), ("events.EventConsumablePlanContext", "participant_registration"), ("bookings.BookingConsumablePlanContext", "booking")} and fidelity is Fidelity.REDACTED:
        return Omitted("Private equipment intent and optional source identity are not disclosed in readable exports.")
    if pair in PRIVATE_FIELDS and fidelity is Fidelity.REDACTED:
        return Redacted("programme_private_redacted")
    if pair in FIVE_CONFIG_FIELDS and fidelity is Fidelity.REDACTED:
        return Omitted("Operator-authored JSON configuration is omitted from readable exports.")
    if pair == ("audit.AuditLog", "meta") and fidelity is Fidelity.REDACTED:
        return Redacted("meta_redacted")
    if pair in CUSTOM_ANSWERS and fidelity is Fidelity.REDACTED:
        return Redacted("custom_answers_redacted")
    if pair in EXTERNAL_REFERENCE_SNAPSHOTS and fidelity is Fidelity.REDACTED:
        return Redacted("external_reference_snapshot_redacted")
    if pair in SAFE_TRANSFORMS and fidelity is Fidelity.REDACTED:
        return Transformed(SAFE_TRANSFORMS[pair])
    if pair in EXTERNAL_REFERENCES and fidelity is Fidelity.PORTABLE:
        return Transformed("Snapshot an external reference; never follow it.")

    model = apps.get_model(label)
    model_field = model._meta.get_field(field_name)
    if fidelity is Fidelity.PORTABLE and (model_field.primary_key or model_field.is_relation):
        return Remapped()
    return Emitted()


from .classification_w7_events import EVENT_OMITTED_FIELDS
ALWAYS_OMITTED.update(EVENT_OMITTED_FIELDS)

ALWAYS_OMITTED[("integrations.MessagingConsent", "lifted_suppression_id")] = "Source-local suppression provenance does not address target protection rows."
ALWAYS_OMITTED.update({
    ("integrations.MessagingConsent", name): "Source sender/proof binding is deployment-local; imported consent is inert."
    for name in ("sender_key", "configuration_generation", "endpoint")
})
from apps.tenant_migration.catalog_events_programme_fields import OMITTED_FIELDS as PROGRAMME_OMITTED_FIELDS
ALWAYS_OMITTED.update(PROGRAMME_OMITTED_FIELDS)
from .classification_l16 import OMITTED_FIELDS as L16_OMITTED_FIELDS  # noqa: E402
ALWAYS_OMITTED.update(L16_OMITTED_FIELDS)
from .classification_e_b8 import ALWAYS_OMITTED as E_B8_OMITTED_FIELDS  # noqa: E402  (parity E-B8)
ALWAYS_OMITTED.update(E_B8_OMITTED_FIELDS)
FIELDS = {}
for _fidelity in Fidelity:
    for _label, _names in EXPORTED_MODEL_FIELDS.items():
        for _name in _names.split():
            FIELDS[(_fidelity, _label, _name)] = _field_disposition(
                _fidelity, _label, _name
            )

    _user = apps.get_model("accounts.User")
    for _field in _user._meta.get_fields():
        if not (_field.concrete or _field.many_to_many):
            continue
        if _field.name in USER_PROJECTIONS[_fidelity]:
            disposition = (
                Remapped()
                if _fidelity is Fidelity.PORTABLE and (_field.primary_key or _field.is_relation)
                else Emitted()
            )
        else:
            disposition = Omitted({
                "retired_at": "Retired staff shells are excluded from tenant exports.",
                "credential_generation": "Source credential fencing is deployment-local.",
                "account_kind": "Readable identity projection omits account context.",
                "staff_makerspace": "Always empty since one account per person; staff roles travel as staff-track rows.",
                "merged_into": "A shell's survivor travels as a closure-bounded alias, never as a closure edge.",
                "merged_at": "Merge time is deployment-local; the target import re-stamps it.",
            }.get(_field.name, "Outside the literal global-user projection."))
        FIELDS[(_fidelity, "accounts.User", _field.name)] = disposition
