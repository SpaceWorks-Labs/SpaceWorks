"""EVT-GAP-B2 promotion of the events `states` cells (decisions 1123, 1150, 1172, 1196).

`apply(matrix)` is called at the end of `matrix_events.py` and `matrix_events_2.py`, before the EVT-ROLES step. Only a
state that is still UNCOVERED (and not a reviewed N/A) is filled, from the new `*_evtb2.py` tests and the cited existing
ones, so it never widens or reorders a cell another lane covered. Not named `matrix_*`, so the guard does not load it as a
registry. Roles and tenancy belong to EVT-ROLES; the staff-invite tenancy cells are the exception left to this lane.
"""
from __future__ import annotations

from .matrix_kit import UNCOVERED

_W = "tests/events/test_states_website_evtb2.py::"
_I = "tests/events/test_states_image_evtb2.py::"
_S = "tests/events/test_states_staff_invites_evtb2.py::"
_C = "tests/events/test_states_collaboration_evtb2.py::"
_D = "tests/events/test_states_certificate_design_evtb2.py::"
_G = "tests/events/test_event_state_certificates_evtgc.py::"
_COLLAB = _C + "test_a_partner_is_invited_accepts_and_is_removed_in_every_state"
_IMAGE = _I + "test_cover_uploads_attaches_and_clears_in_every_state"
_INVITE = _S + "test_staff_invite_is_issued_and_revoked_in_every_state"
_TEMPLATE = _D + "test_template_post_and_put_apply_unless_the_event_is_cancelled"
_REVOKE = _G + "test_revoke_then_reissue_apply_on_a_live_or_completed_event"
_K = "tests/events/test_states_checkin_evtb2.py::"
_R = "tests/events/test_states_registrations_evtb2.py::"
_DUP = "tests/events/test_states_duplicate_evtb2.py::test_an_event_is_duplicated_into_a_draft_in_every_state"
_GR = "tests/events/test_states_staff_grants_evtb2.py::test_a_staff_grant_is_edited_and_revoked_in_every_event_state"
_ST = "tests/events/staged_forms/test_http_states_evtb2.py::"
_SU = "tests/events/test_states_setup_evtb2.py::"
_CD = "tests/events/test_states_cards_evtb2.py::"
_WS = "tests/events/test_states_workshop_evtb2.py::"
_LC = "tests/events/test_states_loan_context_evtb2.py::"
_CAT = "tests/events/test_category_detail_evtb2.py::"
_REFUSED = _G + "test_revoke_applies_but_reissue_is_refused_on_a_cancelled_event"


def _both(live, closed):
    return {"live": list(live), "closed_or_archived": list(closed)}


def _website(prefix):
    rows = {
        ("content", "PUT"): ("test_website_content_saves_live_and_is_read_only_when_terminal",
                             "test_website_content_is_refused_when_terminal"),
        ("release", "POST"): ("test_website_release_toggles_live", "test_website_release_is_refused_when_terminal"),
        ("delay", "POST"): ("test_website_delay_applies_live", "test_website_delay_is_refused_when_terminal"),
        ("assets", "POST"): ("test_website_asset_uploads_and_deletes_live", "test_website_asset_upload_is_refused_when_terminal"),
        ("asset-detail", "DELETE"): ("test_website_asset_uploads_and_deletes_live",
                                     "test_website_asset_delete_is_refused_when_terminal"),
    }
    return {(f"{prefix}-website-{name}", method): _both([_W + live], [_W + closed])
            for (name, method), (live, closed) in rows.items()}


def _single(test):
    return _both([test], [test])


STATES = {
    **_website("admin-event"), **_website("admin-series"),
    **{(name, method): _single(_IMAGE) for name in ("admin-event-image", "admin-event-series-image")
       for method in ("POST", "PUT", "DELETE")},
    **{(name, "POST"): _single(_INVITE) for name in ("admin-event-staff-invites", "admin-series-staff-invites",
                                                      "admin-event-staff-invite-revoke")},
    ("admin-event-collaborators", "PUT"): _single(_COLLAB),
    ("admin-event-collaboration-respond", "POST"): _single(_COLLAB),
    ("admin-event-collaboration-remove", "POST"): _single(_COLLAB),
    ("admin-event-series-collaborators", "PUT"): _single(_COLLAB),
    ("admin-event-series-collaboration-respond", "POST"): _single(_COLLAB),
    ("admin-event-series-collaboration-remove", "POST"): _single(_COLLAB),
    ("admin-event-certificate-template", "POST"): _single(_TEMPLATE),
    ("admin-event-certificate-template", "PUT"): _single(_TEMPLATE),
    ("admin-event-certificate-preview", "POST"): _single(_D + "test_the_certificate_preview_renders_in_every_event_state"),
    ("admin-event-certificate-artwork-presign", "POST"): _single(_D + "test_artwork_presign_applies_unless_the_event_is_cancelled"),
    ("admin-event-certificate-artwork-finalize", "POST"): _single(_D + "test_artwork_finalize_applies_unless_the_event_is_cancelled"),
    ("admin-event-certificate-revoke", "POST"): _both([_REVOKE], [_REVOKE, _REFUSED]),
    ("admin-event-certificate-reissue", "POST"): _both([_REVOKE], [_REVOKE, _REFUSED]),
    **{("admin-event-category-detail", method): _both([_CAT + "test_an_unused_category_renames_and_deletes"],
                                                      [_CAT + "test_a_category_an_event_uses_renames_but_is_never_deleted"])
       for method in ("PATCH", "DELETE")},
    ("admin-event-registration-answers", "PATCH"): _single(_R + "test_staff_registration_answers_edit_in_every_event_state"),
    ("admin-event-registration-list", "POST"): _single(_R + "test_staff_registration_create_by_event_state"),
    ("admin-event-duplicate", "POST"): _single(_DUP),
    ("admin-event-staff-grant-detail", "PATCH"): _single(_GR),
    ("admin-event-staff-grant-revoke", "POST"): _single(_GR),
    **{(f"admin-event-stage-form-{name}", "PATCH" if name == "detail" else "POST"):
       _single(_ST + "test_stage_form_definition_commands_apply_in_every_event_state")
       for name in ("list", "detail", "publish", "retire", "activate")},
    **{(f"admin-event-stage-assignment-{name}", "POST"):
       _single(_ST + "test_stage_assignment_commands_apply_in_every_event_state")
       for name in ("cancel", "extend", "reassign", "reopen")},
    ("admin-event-stage-shortlist", "POST"): _single(_ST + "test_stage_shortlist_publishes_and_withdraws_in_every_event_state"),
    ("admin-event-audience-organizations", "PUT"): _single(_SU + "test_audience_organizations_are_replaced_only_while_the_event_is_not_terminal"),
    ("admin-event-bulk-invites", "POST"): _single(_SU + "test_bulk_invites_allowlist_applies_and_mail_needs_an_open_event"),
    ("admin-event-speakers", "POST"): _single(_SU + "test_a_speaker_is_assigned_in_every_event_state"),
    **{(name, method): _single(_SU + "test_badge_template_and_pdf_apply_unless_the_event_is_cancelled")
       for name, method in (("admin-event-badge-template", "PUT"), ("admin-event-badges-pdf", "POST"))},
    ("admin-event-card-settings", "PUT"): _single(_CD + "test_card_settings_save_in_every_event_state"),
    ("admin-event-card-scan", "POST"): _single(_CD + "test_card_scan_finds_in_every_state_and_checks_in_unless_cancelled"),
    ("admin-event-workshop-machines", "POST"): _single(_WS + "test_a_workshop_machine_is_linked_only_while_the_event_is_open"),
    ("admin-event-workshop-machine-link", "DELETE"): _single(_WS + "test_a_workshop_machine_link_ends_in_every_event_state"),
    ("admin-event-workshop-machine-replacement", "POST"): _single(_WS + "test_a_cancelled_machine_booking_is_replaced_only_while_the_event_is_open"),
    ("admin-request-event-context", "PUT"): _single(_LC + "test_a_request_is_linked_only_to_an_open_event"),
    ("admin-request-event-context", "DELETE"): _single(_LC + "test_a_request_event_link_is_removed_in_every_event_state"),
    ("admin-event-check-in-offline-sync", "POST"): _single(_K + "test_staff_offline_sync_applies_unless_the_event_is_cancelled"),
    ("event-check-in-station-session", "POST"): _single(_K + "test_a_station_session_starts_unless_the_event_is_cancelled"),
    ("event-check-in-station-session", "DELETE"): _single(_K + "test_station_sync_and_session_clear_by_event_state"),
    ("event-check-in-station-sync", "POST"): _single(_K + "test_station_sync_and_session_clear_by_event_state"),
    ("admin-event-check-in-station", "DELETE"): _single(_K + "test_the_station_is_disabled_in_every_event_state"),
    ("admin-event-check-in-station-reveal", "POST"): _single(_K + "test_the_station_pin_is_revealed_after_step_up_in_every_event_state"),
}

TENANCY = {
    **{("admin-event-category-detail", method): [_CAT + "test_a_foreign_category_answers_exactly_like_a_missing_id"]
       for method in ("PATCH", "DELETE")},
    ("admin-event-staff-invites", "POST"): [_S + "test_a_foreign_staff_invite_create_answers_exactly_like_a_missing_target"],
    ("admin-series-staff-invites", "POST"): [_S + "test_a_foreign_staff_invite_create_answers_exactly_like_a_missing_target"],
    ("admin-event-staff-invite-revoke", "POST"): [_S + "test_a_foreign_staff_invite_revoke_answers_exactly_like_a_missing_id"],
}


def apply(matrix):
    for key, entry in matrix.items():
        for state, nodes in STATES.get(key, {}).items():
            if state not in entry["na"] and entry["states"].get(state, UNCOVERED) == UNCOVERED:
                entry["states"][state] = nodes
        if key in TENANCY and entry["tenancy"] == UNCOVERED and "tenancy" not in entry["na"]:
            entry["tenancy"] = list(TENANCY[key])
