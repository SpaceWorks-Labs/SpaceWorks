"""Stable operation IDs and deterministic timing options in the generated OpenAPI contract."""
import json
import re
from collections import Counter
from pathlib import Path

import pytest
from drf_spectacular.drainage import GENERATOR_STATS
from drf_spectacular.generators import SchemaGenerator

HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options", "trace")

EXPECTED_OPERATION_IDS = {
    ("get", "/api/v1/admin/card-designs/{id}/revisions"): "api_v1_admin_card_designs_revisions_list",
    ("get", "/api/v1/admin/card-designs/{id}/revisions/{revision}"): "api_v1_admin_card_designs_revisions_retrieve",
    ("get", "/api/v1/admin/events/{id}/broadcasts/"): "api_v1_admin_events_broadcasts_list",
    ("get", "/api/v1/admin/events/{id}/broadcasts/{campaign_id}/"): "api_v1_admin_events_broadcasts_retrieve",
    ("get", "/api/v1/admin/events/{id}/help/"): "api_v1_admin_events_help_list",
    ("get", "/api/v1/admin/events/{id}/help/{help_id}/"): "api_v1_admin_events_help_retrieve",
    ("get", "/api/v1/admin/events/{id}/help-types/"): "api_v1_admin_events_help_types_list",
    ("get", "/api/v1/admin/events/{id}/help-types/{type_id}/"): "api_v1_admin_events_help_types_retrieve",
    ("get", "/api/v1/admin/events/{id}/judging-rounds/"): "api_v1_admin_events_judging_rounds_list",
    ("get", "/api/v1/admin/events/{id}/judging-rounds/{round_id}/"): "api_v1_admin_events_judging_rounds_retrieve",
    ("get", "/api/v1/admin/events/{id}/mentor-rounds/"): "api_v1_admin_events_mentor_rounds_list",
    ("get", "/api/v1/admin/events/{id}/mentor-rounds/{round_id}/"): "api_v1_admin_events_mentor_rounds_retrieve",
    ("get", "/api/v1/admin/events/{id}/prizes/"): "api_v1_admin_events_prizes_list",
    ("get", "/api/v1/admin/events/{id}/prizes/{prize_id}/"): "api_v1_admin_events_prizes_retrieve",
    ("get", "/api/v1/admin/events/{id}/reimbursements/claims/"): "api_v1_admin_events_reimbursements_claims_list",
    ("get", "/api/v1/admin/events/{id}/reimbursements/claims/{claim_id}/"):
        "api_v1_admin_events_reimbursements_claims_retrieve",
    ("get", "/api/v1/admin/events/{id}/roles/"): "api_v1_admin_events_roles_list",
    ("get", "/api/v1/admin/events/{id}/roles/{assignment_id}/"): "api_v1_admin_events_roles_retrieve",
    ("get", "/api/v1/admin/events/{id}/shifts/"): "api_v1_admin_events_shifts_list",
    ("get", "/api/v1/admin/events/{id}/shifts/{shift_id}/"): "api_v1_admin_events_shifts_retrieve",
    ("get", "/api/v1/admin/events/{id}/stage-forms/"): "api_v1_admin_events_stage_forms_list",
    ("get", "/api/v1/admin/events/{id}/stage-forms/{stage_form_id}/"): "api_v1_admin_events_stage_forms_retrieve",
    ("get", "/api/v1/admin/events/{id}/submissions/"): "api_v1_admin_events_submissions_list",
    ("get", "/api/v1/admin/events/{id}/submissions/{submission_id}/"): "api_v1_admin_events_submissions_retrieve",
    ("get", "/api/v1/admin/events/{id}/submissions/{submission_id}/integrity/"):
        "api_v1_admin_events_submissions_integrity_retrieve",
    ("get", "/api/v1/admin/events/{id}/submissions/integrity/"): "api_v1_admin_events_submissions_integrity_list",
    ("get", "/api/v1/admin/events/{id}/teams/"): "api_v1_admin_events_teams_list",
    ("get", "/api/v1/admin/events/{id}/teams/{team_id}/"): "api_v1_admin_events_teams_retrieve",
    ("get", "/api/v1/admin/events/{id}/tracks/"): "api_v1_admin_events_tracks_list",
    ("get", "/api/v1/admin/events/{id}/tracks/{track_id}/"): "api_v1_admin_events_tracks_retrieve",
    ("get", "/api/v1/admin/events/{id}/volunteer-postings/"): "api_v1_admin_events_volunteer_postings_list",
    ("get", "/api/v1/admin/events/{id}/volunteer-postings/{posting_id}/"):
        "api_v1_admin_events_volunteer_postings_retrieve",
    ("get", "/api/v1/admin/makerspace/{makerspace_id}/audit-verifications"):
        "api_v1_admin_makerspace_audit_verifications_list",
    ("get", "/api/v1/admin/makerspace/{makerspace_id}/audit-verifications/{run_id}"):
        "api_v1_admin_makerspace_audit_verifications_retrieve",
    ("get", "/api/v1/admin/makerspace/{makerspace_id}/disputes"): "api_v1_admin_makerspace_disputes_list",
    ("get", "/api/v1/admin/makerspace/{makerspace_id}/disputes/{dispute_id}"):
        "api_v1_admin_makerspace_disputes_retrieve",
    ("get", "/api/v1/admin/makerspace/{makerspace_id}/finance/entries"): "api_v1_admin_makerspace_finance_entries_list",
    ("get", "/api/v1/admin/makerspace/{makerspace_id}/finance/entries/{entry_id}"):
        "api_v1_admin_makerspace_finance_entries_retrieve",
    ("post", "/api/v1/admin/makerspace/{makerspace_id}/presence-displays/{id}/link"):
        "api_v1_admin_makerspace_presence_displays_link_rotate_create",
    ("post", "/api/v1/admin/makerspace/{makerspace_id}/presence-displays/link"):
        "api_v1_admin_makerspace_presence_displays_link_provision_create",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/event-certificate-library/"):
        "api_v1_admin_makerspaces_event_certificate_library_list",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/"):
        "api_v1_admin_makerspaces_event_certificate_library_retrieve",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/revisions/"):
        "api_v1_admin_makerspaces_event_certificate_library_revisions_list",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/revisions/{revision_id}/"):
        "api_v1_admin_makerspaces_event_certificate_library_revisions_retrieve",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/event-payouts/"): "api_v1_admin_makerspaces_event_payouts_list",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/"):
        "api_v1_admin_makerspaces_event_payouts_retrieve",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/machine-materials"):
        "api_v1_admin_makerspaces_machine_materials_list",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/machine-materials/{id}"):
        "api_v1_admin_makerspaces_machine_materials_retrieve",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/member-units"): "api_v1_admin_makerspaces_member_units_list",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/member-units/{id}"):
        "api_v1_admin_makerspaces_member_units_retrieve",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/quizzes"): "api_v1_admin_makerspaces_quizzes_list",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/quizzes/{id}"): "api_v1_admin_makerspaces_quizzes_retrieve",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/saved-report-views"):
        "api_v1_admin_makerspaces_saved_report_views_list",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/saved-report-views/{id}"):
        "api_v1_admin_makerspaces_saved_report_views_retrieve",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/saved-views"): "api_v1_admin_makerspaces_saved_views_list",
    ("get", "/api/v1/admin/makerspaces/{makerspace_id}/saved-views/{id}"):
        "api_v1_admin_makerspaces_saved_views_retrieve",
    ("get", "/api/v1/admin/platform/backup-destinations"): "api_v1_admin_platform_backup_destinations_list",
    ("get", "/api/v1/admin/platform/backup-destinations/{destination_id}"):
        "api_v1_admin_platform_backup_destinations_retrieve",
    ("get", "/api/v1/booking-integration/bookings/"): "api_v1_booking_integration_bookings_list",
    ("get", "/api/v1/booking-integration/bookings/{id}/"): "api_v1_booking_integration_bookings_retrieve",
    ("get", "/api/v1/booking-integration/resources/"): "api_v1_booking_integration_resources_list",
    ("get", "/api/v1/booking-integration/resources/{id}/"): "api_v1_booking_integration_resources_retrieve",
    ("get", "/api/v1/events/"): "api_v1_events_list",
    ("get", "/api/v1/events/{id}/"): "api_v1_events_retrieve",
    ("get", "/api/v1/events/orders/"): "api_v1_events_orders_list",
    ("get", "/api/v1/events/orders/{id}/"): "api_v1_events_orders_retrieve",
    ("get", "/api/v1/integrations/makerspace/{makerspace_id}/channels"): "api_v1_integrations_makerspace_channels_list",
    ("get", "/api/v1/integrations/makerspace/{makerspace_id}/channels/{channel}"):
        "api_v1_integrations_makerspace_channels_retrieve",
    ("get", "/api/v1/member/event-payouts/"): "api_v1_member_event_payouts_list",
    ("get", "/api/v1/member/event-payouts/{obligation_id}/"): "api_v1_member_event_payouts_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/account/exports"):
        "api_v1_member_makerspaces_account_exports_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/account/exports/{job_id}"):
        "api_v1_member_makerspaces_account_exports_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/directory"): "api_v1_member_makerspaces_directory_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/directory/{membership_id}"):
        "api_v1_member_makerspaces_directory_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/event-registrations/{id}/calendar.ics"):
        "api_v1_member_makerspaces_event_registrations_calendar_by_registration_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/event-registrations/calendar.ics"):
        "api_v1_member_makerspaces_event_registrations_calendar_feed_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/help/"):
        "api_v1_member_makerspaces_events_help_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/help/{help_id}/"):
        "api_v1_member_makerspaces_events_help_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/"):
        "api_v1_member_makerspaces_events_participant_resumes_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/{asset_id}/"):
        "api_v1_member_makerspaces_events_participant_resumes_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/role-applications/"):
        "api_v1_member_makerspaces_events_role_applications_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/"):
        "api_v1_member_makerspaces_events_role_applications_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/role-postings/"):
        "api_v1_member_makerspaces_events_role_postings_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/role-postings/{posting_id}/"):
        "api_v1_member_makerspaces_events_role_postings_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/"):
        "api_v1_member_makerspaces_events_shift_signups_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/{signup_id}/"):
        "api_v1_member_makerspaces_events_shift_signups_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/teams/"):
        "api_v1_member_makerspaces_events_teams_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/"):
        "api_v1_member_makerspaces_events_teams_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/orders/"): "api_v1_member_makerspaces_orders_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/orders/{order_id}/"):
        "api_v1_member_makerspaces_orders_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/profile/timeline"):
        "api_v1_member_makerspaces_profile_timeline_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/profile/timeline/{id}"):
        "api_v1_member_makerspaces_profile_timeline_retrieve",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/quizzes"): "api_v1_member_makerspaces_quizzes_list",
    ("get", "/api/v1/member/makerspaces/{makerspace_id}/quizzes/{id}"): "api_v1_member_makerspaces_quizzes_retrieve",
    ("get", "/api/v1/member/profile/timeline"): "api_v1_member_profile_timeline_list",
    ("get", "/api/v1/member/profile/timeline/{id}"): "api_v1_member_profile_timeline_retrieve",
    ("get", "/api/v1/member/projects"): "api_v1_member_projects_list",
    ("get", "/api/v1/member/projects/{id}"): "api_v1_member_projects_retrieve",
    ("get", "/api/v1/member/shop/orders/"): "api_v1_member_shop_orders_list",
    ("get", "/api/v1/member/shop/orders/{id}/"): "api_v1_member_shop_orders_retrieve",
    ("get", "/api/v1/public/{makerspace_slug}/events-calendar.ics"):
        "api_v1_public_events_calendar_by_makerspace_retrieve",
    ("get", "/api/v1/public/{makerspace_slug}/events/{public_token}/calendar.ics"):
        "api_v1_public_events_calendar_by_event_token_retrieve",
    ("get", "/api/v1/public/event-codes/{code}/"): "api_v1_public_event_codes_by_code_retrieve",
    ("get", "/api/v1/public/event-codes/{public_token}/"): "api_v1_public_event_codes_by_token_retrieve",
    ("get", "/api/v1/public/event-programmes/{public_token}/gallery/"): "api_v1_public_event_programmes_gallery_list",
    ("get", "/api/v1/public/event-programmes/{public_token}/gallery/{entry_public_id}/"):
        "api_v1_public_event_programmes_gallery_retrieve",
    ("get", "/api/v1/public/organizations/"): "api_v1_public_organizations_list",
    ("get", "/api/v1/public/organizations/{slug}/"): "api_v1_public_organizations_retrieve",
    ("get", "/api/v1/space-displays/{token}/state/"): "api_v1_space_displays_state_by_path_token_retrieve",
    ("get", "/api/v1/space-displays/state/"): "api_v1_space_displays_state_by_header_token_retrieve",
    ("get", "/embed/{makerspace_slug}/{kind}/{public_token}/"): "embed_by_kind_and_token_retrieve",
    ("get", "/embed/{makerspace_slug}/{public_token}/"): "embed_by_token_retrieve",
    ("get", "/share/e/{code}/"): "share_e_by_code_retrieve",
    ("get", "/share/e/{public_token}/"): "share_e_by_token_retrieve",
    ("get", "/share/e/{code}/cover/"): "share_e_cover_by_code_retrieve",
    ("get", "/share/e/{public_token}/cover/"): "share_e_cover_by_token_retrieve",
}

COMMITTED_SCHEMA = Path(__file__).resolve().parents[3] / "frontend" / "openapi-schema.json"
# Renames someone decided on: (method, path) -> the new name. Client generators turn the operationId into a method name,
# so an unlisted rename breaks app code that did not change.
REVIEWED_RENAMES = {}


@pytest.fixture(scope="module")
def document():
    GENERATOR_STATS.reset()
    return SchemaGenerator().get_schema(request=None, public=True)


@pytest.fixture(scope="module")
def operation_ids(document):
    return {
        (method, path): operation["operationId"]
        for path, item in document["paths"].items()
        for method, operation in item.items()
        if method in HTTP_METHODS
    }


def test_operation_ids_are_unique(operation_ids):
    counts = Counter(operation_ids.values())
    assert sorted(name for name, count in counts.items() if count > 1) == []


def test_operation_ids_have_no_numeric_suffixes(operation_ids):
    assert sorted(name for name in operation_ids.values() if re.search(r"_\d+$", name)) == []


def test_collision_pairs_have_explicit_operation_ids(operation_ids):
    assert {route: operation_ids.get(route) for route in EXPECTED_OPERATION_IDS} == EXPECTED_OPERATION_IDS


def test_a_released_operation_keeps_its_name(operation_ids):
    """A list that becomes a page turns `..._list` into `..._retrieve` unless its name is written down (journeys-fix-r2 F8)."""
    committed = json.loads(COMMITTED_SCHEMA.read_text(encoding="utf-8"))["paths"]
    renamed = {
        (method, path): (operation["operationId"], operation_ids[method, path])
        for path, item in committed.items()
        for method, operation in item.items()
        if (method, path) in operation_ids and operation["operationId"] != operation_ids[method, path]
        and operation_ids[method, path] != REVIEWED_RENAMES.get((method, path))
    }
    assert renamed == {}


def test_timing_event_options_are_sorted(document):
    expected_keys = [
        "event_payout.details_reminder",
        "event_payout.payee_review_required",
        "reimbursement.award_reminder",
        "reimbursement.claim_appealed",
        "reimbursement.claim_reminder",
        "reimbursement.claim_submitted",
        "reimbursement.queue",
    ]
    event_option_keys = {
        name: list(component["properties"]["event_options"]["properties"])
        for name, component in document["components"]["schemas"].items()
        if "event_options" in component.get("properties", {})
    }
    assert event_option_keys == {
        "PatchedTimingPolicy": expected_keys,
        "TimingPolicy": expected_keys,
    }
