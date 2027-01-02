"""Success schemas for declared responses keyed by (status, media type) (D07 round 5).

drf-spectacular lets a view declare `{(200, "image/png"): OpenApiTypes.BINARY, (200, "application/pdf"): ...}`. The
census used to read only plain integer keys, so every such download was "ambiguous success". The declaration is still
the only source: the status comes from the key, and a download is proved by the media types the view DECLARED, never by
what a control happened to return.
"""


def _binary(schema, media=None):
    from drf_spectacular.types import OpenApiTypes
    declared = getattr(schema, "response", schema)  # OpenApiResponse(bytes, ...) documents a private image/file
    # A CSV export is declared as `(200, "text/csv"): STR`: a text download, proved by its media type like a binary one.
    return declared is OpenApiTypes.BINARY or declared is bytes or (declared is OpenApiTypes.STR and media == "text/csv")


def media_successes(declared):
    """[(status, schema)] with one entry per 2xx status; a status whose media entries are all binary collapses to
    (status, ("__binary__", media...)), a status with one entry keeps that entry, any other mixture stays two entries."""
    grouped = {}
    for key, schema in declared.items():
        code, media = (key if isinstance(key, tuple) and len(key) == 2 else (key, None))
        if str(code).isdigit() and 200 <= int(code) < 300:
            grouped.setdefault(int(code), []).append((media, schema))
    result = []
    for status, entries in sorted(grouped.items()):
        if len(entries) == 1 and _binary(entries[0][1], entries[0][0]):
            media = entries[0][0]
            result.append((status, ("__binary__", *((media,) if media else ()))))
        elif len(entries) == 1:
            result.append((status, entries[0][1]))
        elif all(media and _binary(schema, media) for media, schema in entries):
            result.append((status, ("__binary__", *(media for media, _schema in entries))))
        else:
            result.extend((status, schema) for _media, schema in entries)  # ambiguous: a caller still refuses it
    return result


def binary_witness(response, media):
    """A non-empty body whose Content-Type is one of the declared media types (a JSON body is not a download)."""
    if getattr(response, "streaming", False):
        body = b"".join(response.streaming_content)
    else:
        body = response.content
    kind = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    return bool(body) and (kind in media if media else not kind.endswith("json"))


def raw_object_fields(schema):
    """`required` of a raw OpenAPI object schema (the adapter admin routes document plain dicts this way), or ()."""
    if isinstance(schema, dict) and schema.get("type") == "object" and isinstance(schema.get("required"), list):
        return tuple(name for name in schema["required"] if isinstance(name, str))
    return ()


def polymorphic_fields(schema):
    """Fields EVERY branch of a PolymorphicProxySerializer declares as required or read-only: the common witness."""
    from drf_spectacular.utils import PolymorphicProxySerializer
    from rest_framework import serializers
    if not isinstance(schema, PolymorphicProxySerializer):
        return ()
    branches = schema.serializers.values() if isinstance(schema.serializers, dict) else schema.serializers
    sets = []
    for branch in branches:
        branch = branch() if isinstance(branch, type) else branch
        if isinstance(branch, serializers.ListSerializer) or not isinstance(branch, serializers.Serializer):
            return ()
        sets.append({name for name, field in branch.fields.items() if field.required or field.read_only})
    common = set.intersection(*sets) if sets else set()
    return tuple(sorted(common))


def declared_witness(op):
    """Reviewed result witness for a union response whose branches share no declared required field (round 13).

    `AnalyticsView` answers `reports.report_data`: a `ReportResult` report is `{report_key, rows, typed_rows, meta}`; the
    `summary` report is the legacy totals dict (`_legacy("summary", ("products", "assets", ...))`)."""
    from apps.operations.views_reports import AnalyticsView
    if op.cls is AnalyticsView:
        return ("products", "assets") if op.bare_name == "analytics-summary" else ("rows", "typed_rows")
    return SETTINGS_FIELDS.get(op.bare_name, ()) or PROJECTED_FIELDS.get((op.bare_name, op.method), ())


SETTINGS_FIELDS = {
    # 1273 lane 5: the booking-rules serializer projects all eight persisted rule fields on GET and PATCH; backend/apps/bookings/serializers_space_write.py:78-90
    "admin-bookable-space-booking-rules": (
        "min_booking_duration_minutes", "max_booking_duration_minutes", "booking_lead_time_minutes", "max_booking_advance_days",
        "buffer_before_minutes", "buffer_after_minutes", "cancellation_cutoff_hours", "approval_mode",
    ),
    # 1290 sweep: require the persisted reservation timing fields; backend/apps/hardware_requests/loan_depth_views.py:66-69,190-212
    "admin-loan-reservation-policy": ("pickup_window_hours", "reservation_max_days_ahead", "waitlist_offer_hours"),
    # 1290 sweep: require the reminder projection, including nullable overrides; backend/apps/admin_api/views_machine_type_policy.py:20-27,47-65
    "admin-machine-type-policy": ("cert_reminder_days", "reminder_lead_days", "grace_days"),
    # 1290 sweep: require the stocktake policy projection; backend/apps/operations/views_stocktake_discipline.py:47-50,85-103
    "stocktake-policy": ("blind_default", "variance_threshold"),
    # 1290 sweep: require the minors, volunteer and join settings; backend/apps/admin_api/views_community_minors.py:74-94
    "admin-community-policy": (
        "minors_admitted", "minors_minimum_age", "adult_age", "guardian_must_be_present", "minors_may_borrow",
        "minors_may_use_machines", "consent_valid_days", "volunteer_minutes_per_credit", "volunteer_credit_kind",
        "volunteer_credit_amount", "volunteer_credit_days", "join_followup_enabled", "join_followup_delay_hours",
    ),
    # 1290 sweep: require the guest policy's entitlements and limits; backend/apps/makerspaces/guest_pass_policy.py:15-20
    "admin-guest-pass-policy": (
        "guest_borrowing_mode", "guest_machine_mode", "sponsored_liability", "walk_in_registration_creates",
        "waiver_required_on_site", "waiver_gate_without_passes", "sponsor_min_tenure_days",
        "max_concurrent_guests_per_sponsor", "sponsor_must_be_present", "visits_before_join_prompt", "hard_visit_cap",
        "day_pass_daily_cap",
    ),
    # 1290 sweep: require the service intake and charge settings; backend/apps/admin_api/views_machine_job_board.py:25-41,135-161
    "admin-machine-type-job-settings": (
        "accepts_job_requests", "max_open_jobs", "max_job_minutes", "runs_unattended", "file_groups", "quote_mode",
        "quote_above_amount", "payment_timing", "member_fault_charge",
    ),
    # 1290 sweep: require the normalized member card layout; backend/apps/makerspaces/member_card_templates.py:16-30,85-94
    "admin-member-card-template": (
        "version", "page", "orientation", "card_width_mm", "card_height_mm", "margin_mm", "gap_mm", "front_fields",
        "back_text", "include_photo", "include_qr", "name_font_size_pt", "font_size_pt", "crop_marks",
    ),
    # 1290 sweep: require the normalized answer-free layout; backend/apps/bookings/views_passes.py:39-53
    "admin-booking-pass-template": (
        "version", "paper_size", "orientation", "page_width_mm", "page_height_mm", "card_width_mm", "card_height_mm",
        "margin_mm", "gap_mm", "grid_mm", "elements",
    ),
}


PROJECTED_FIELDS = {
    # list-or-page union without ?page: the plain list of the caller's own certificates; apps/events/certificates/output_views.py MINE
    ("events-programme-member-certificates", "GET"): ("__nonempty_list__",),
    # the same union: the plain list of the caller's own charges in the space; apps/payments/views_member.py
    ("member-payment-history", "GET"): ("__nonempty_list__",),
    # the same union: the plain list of the guests this member invited; apps/makerspaces/views_guest_passes.py
    ("member-sponsored-guests", "GET"): ("__nonempty_list__",),
    ("admin-event-certificate-template", "GET"): ("parameters", "event_version", "own_designs"),
    ("admin-event-series-detail", "PATCH"): ("series", "created_occurrence_ids", "removed_occurrence_ids",
                                             "affected_count"),
    # 1273 lane 5: without ?machine_type=3d_printer the report is MachineServiceReportSerializer; the polymorphic union's branches share no field; backend/apps/machines/service_reports_views.py:58-63
    ("admin-makerspace-machine-service-report", "GET"): ("status_totals", "machines", "consumption", "failure_summary"),
    # 1290 sweep: use the normalized template returned by both handlers; backend/apps/events/views_badges.py:35-50
    ("admin-event-badge-template", "GET"): ("version", "paper_size", "fields", "elements"),
    ("admin-event-badge-template", "PUT"): ("version", "paper_size", "fields", "elements"),
    # 1290 sweep: require the event ID-card and ticket designs when both domains are enabled; backend/apps/events/id_cards_views.py:83-94
    ("admin-event-card-designs", "GET"): ("event_card", "event_ticket"),
    # 1290 sweep: settings readers project the switches even though each input field is optional; backend/apps/events/views_participation.py:22-36,50-59
    ("events-programme-admin-participation-settings", "GET"): ("stage_advanced_email", "attendance_free_on_no", "crew_signup_open", "crew_approval_required", "crew_public_section"),
    ("events-programme-admin-participation-settings", "PATCH"): ("stage_advanced_email", "attendance_free_on_no", "crew_signup_open", "crew_approval_required", "crew_public_section"),
    # 1290 sweep: the sales settings serializer always projects the persisted settings; backend/apps/events/views_ticketing_staff.py:76-99
    ("admin-event-sales-settings", "GET"): ("booking_fee_fixed", "booking_fee_bps", "max_tickets_per_order", "transfers_allowed", "type_changes_allowed", "transfer_cutoff_hours"),
    ("admin-event-sales-settings", "PUT"): ("booking_fee_fixed", "booking_fee_bps", "max_tickets_per_order", "transfers_allowed", "type_changes_allowed", "transfer_cutoff_hours"),
    # 1290 sweep: require the GSTN header and export sections in the documented object response; backend/apps/operations/reports_tax_gst_json.py:64-95
    ("billing-tax-gstr1-json", "GET"): ("gstin", "fp", "version", "hash", "b2b", "b2cl", "b2cs", "cdnr", "exp", "hsn", "doc_issue", "nil"),
}


# The control's own success where a second declared status answers another request.
CREATES = {
    ("admin-guardian-terms", "POST"): 201,  # 200 is the dry run, which publishes nothing
    ("admin-guest-passes", "POST"): 201,  # 202 invites an address nobody in the space uses
    ("admin-guest-pass-sale", "POST"): 201,
    ("admin-membership-list-create", "POST"): 201,  # 202 asks an existing account to join
}


def selected_success(op, declared):
    # 1290 sweep: no archive query selects the declared JSON bundle; backend/apps/analytics/grafana_api.py:97-115
    # The review-control fakes (test_review_control_census_D07) are bare namespaces without a route name.
    name = getattr(op, "bare_name", None)
    created = CREATES.get((name, op.method))
    if created in declared:
        return {created: declared[created]}
    if op.method == "GET":
        media = {
            "admin-event-certificate-template": "application/json",  # No font query selects the layout.
            "admin-card-design-font-file": "font/ttf",  # Outfit/400 with no coverage query selects bytes.
        }.get(name)
        if media is not None and (200, media) in declared:
            return {(200, media): declared[200, media]}
    # The control player has no linked remote assets. Delete returns the declared
    # 204; a 200 carries the count of remote cleanup failures.
    if (name, op.method) == ("admin-anthias-player", "DELETE") and 200 in declared and 204 in declared:
        return {status: schema for status, schema in declared.items() if status != 200}
    # The admitted control creates a fresh invitation. Only its keyed replay returns 200 without a token.
    if (name, op.method) == ("admin-organization-invitations", "POST") and 200 in declared and 201 in declared:
        return {status: schema for status, schema in declared.items() if status != 200}
    if (name, op.method) == ("admin-makerspace-grafana-bundle", "GET"):
        json_key, zip_key = (200, "application/json"), (200, "application/zip")
        if json_key in declared and zip_key in declared:
            return {status: schema for status, schema in declared.items() if status != zip_key}
    # 1290 sweep: CSV dry-run and stage-form preview commands select the declared JSON/200 branch; backend/apps/card_designs/views_library.py:71-84 and backend/apps/events/staged_forms/views_admin.py:77-82
    # views_application.py: saving a draft answers `201 if created else 200`, and the control's first save creates.
    if (name, op.method) == ("events-programme-member-application-detail", "PATCH") and 201 in declared:
        return {status: schema for status, schema in declared.items() if status != 200}
    # views_uploads.py AssetCommandView: `202 if self.action == "complete" else 200`, one class mounted per action.
    callback = getattr(op, "callback", None)
    # The "complete" mounts take the class default, so it is not among the initkwargs.
    action = getattr(callback, "view_initkwargs", {}).get("action", getattr(getattr(callback, "cls", None), "action", None))
    if action in {"complete", "abort"} and 200 in declared and 202 in declared:
        return {status: schema for status, schema in declared.items() if status == (202 if action == "complete" else 200)}
    key = {
        ("admin-card-design-csv-merge", "POST"): (200, "application/pdf"),
        ("admin-event-stage-form-activate", "POST"): 202,
    }.get((name, op.method))
    if key is not None and 200 in declared and key in declared:
        return {status: schema for status, schema in declared.items() if status != key}
    return declared
