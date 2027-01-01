"""D01 rows for the event, space-move and staff writes. Each is written from its serializer and view."""
from urllib.parse import urlencode
from uuid import uuid4

from tests.census.http_proof_census_D01 import answer_of
from tests.census.http_rows_spec_census_D01 import (
    BIG, Row, Use, bag, choice, codes, flag, many, money, nested, text, uuid, when, whole)

COMMAND = {"operation_id": uuid(req=True), "expected_version": whole(0, req=True)}
SPONSOR = {**COMMAND, "label": text(200), "active": flag(), "track_ids": many(whole(1), hi=50)}
SUBJECT = {"subject_kind": text(48), "subject_id": whole(1)}
CARDS = {"operation_id": uuid(req=True), "card_ids": many(whole(1), 1, 100, req=True)}
_SPONSORS = "tests/fork_parity/test_lim_g_event_sponsors.py::test_sponsor_crud_replays_commands_and_audits_every_write"
_REPORTS = "tests/operations/test_report_export_writes_d11.py::test_an_export_is_queued_ticketed_and_downloaded_once"
_WRITES = "tests/flows/test_write_audit_rows_d11m.py::"
_PLATFORM = "tests/admin_api/test_platform_writes_d11.py::"


def refused_as(response, status, code):
    assert (response.status_code, answer_of(response).get("code")) == (status, code), answer_of(response)


def names(response, field):
    assert response.status_code == 400 and field in answer_of(response), (response.status_code, answer_of(response))


def key_is_the_operation(http, body):
    """The `Idempotency-Key` header must repeat the body's operation id."""
    for key in ("", str(uuid4())):
        refused_as(http.send(body, HTTP_IDEMPOTENCY_KEY=key), 400, "idempotency_key_required")


def sponsor_delete(http, _body):
    """A DELETE carries its command in the query and the header, not in a body."""
    path = http.path.partition("?")[0]
    for query, key, field, code in (
            ({}, str(uuid4()), "expected_version", "null"),
            ({"expected_version": -1}, str(uuid4()), "expected_version", "min_value"),
            ({"expected_version": "x"}, str(uuid4()), "expected_version", "invalid"),
            ({"expected_version": 2}, "not a uuid", "operation_id", "invalid"),
            ({"expected_version": 2}, "", "operation_id", "invalid")):
        response = http.forward(url=f"{path}?{urlencode(query)}", HTTP_IDEMPOTENCY_KEY=key)
        refused_as(response, 400, "invalid_input")
        assert code in codes(response.data["fields"][field]), (query, key, response.data)


def badge_code(http, _body):
    """Exactly one of the two codes. A malformed token answers like an unknown one, so it says nothing."""
    token = str(uuid4())
    for value in ("not a uuid", None, token):
        assert http.send({"checkin_token": value}).status_code == 404
    names(http.send({"credential": "x" * 81}), "credential")
    names(http.send({"credential": ""}), "credential")
    names(http.send({"credential": None}), "credential")
    for body in ({}, {"checkin_token": token, "credential": "x"}, {"checkin_token": token, "other": 1}, [1]):
        names(http.send(body), "non_field_errors")


def subject_pair(http, _body):
    """A report subject is a kind and an id together, and a kind the server knows."""
    names(http.send({"subject_kind": "member"}), "non_field_errors")
    names(http.send({"subject_id": 1}), "non_field_errors")
    names(http.send({"subject_kind": "no-such-kind", "subject_id": 1}), "subject_kind")


def no_subject_filters(http, _body):
    """A deployment report spans every space, so it takes no subject filter at all."""
    for body in ({"subject_kind": "member", "subject_id": 1}, {"subject_kind": "member"}, {"subject_id": 1}):
        response = http.send(body)
        assert response.status_code == 400 and "cannot be scheduled or aggregated" in str(answer_of(response)), answer_of(response)


def download_ticket(http, _body):
    """The form ticket is the credential: any other value is 401, and only a form is read."""
    form = "application/x-www-form-urlencoded"
    for body in ({}, {"ticket": ""}, {"ticket": "wrong"}, {"ticket": "x" * 4097}):
        refused_as(http.forward(urlencode(body), form), 401, "report_download_ticket_invalid")
    assert http.forward('{"ticket": "wrong"}', "application/json").status_code in {401, 415}


def typed_name(http, body):
    names(http.send({**body, "confirm": body["confirm"] + " no"}), "confirm")


def each_card_once(http, body):
    names(http.send({**body, "card_ids": body["card_ids"] * 2}), "card_ids")
    names(http.send({**body, "card_ids": [BIG]}), "card_ids")


def credits_need_a_currency(http, body):
    for review, field in (({"credit_ids": [1]}, "currency"), ({"credit_ids": [1, 1], "currency": "eur"}, "credit_ids")):
        response = http.send({**body, "credit_review": review})
        names(response, "credit_review")
        assert field in response.data["credit_review"], response.data


EVENTS = [
    Row("events-programme-admin-sponsors-list", "POST", {**SPONSOR, "label": text(200, req=True)}, _SPONSORS,
        args={"world": Use("sponsor_world")}, ok=201, audit="event.programme.sponsor_created",
        accept={"label": "x" * 200, "expected_version": 0}, unknown=True, fields_key="fields", extra=key_is_the_operation),
    Row("events-programme-admin-sponsors-detail", "PATCH", SPONSOR, _SPONSORS, args={"world": Use("sponsor_world")},
        audit="event.programme.sponsor_updated", accept={"label": "x" * 200}, unknown=True, fields_key="fields",
        extra=key_is_the_operation),
    Row("events-programme-admin-sponsors-detail", "DELETE", COMMAND, _SPONSORS, hit=3, args={"world": Use("sponsor_world")},
        ok=204, audit="event.programme.sponsor_deleted", extra=sponsor_delete, only_extra=True),
    Row("admin-event-registration-approve", "POST", {"expected_version": whole(1)},
        "tests/events/test_registration_policy.py::test_approval_endpoints_are_scoped_and_documented",
        audit="event.registration_approved", unknown=True),
    Row("admin-event-registration-requote", "POST", {"amount": money(13, 3, 0, req=True)},
        "tests/events/test_b14_r2_quote_currency.py::"
        "test_a_waiting_quote_in_the_old_currency_is_not_charged_until_quoted_again", audit="event.registration_requoted"),
    Row("admin-event-badge-desk", "POST", {"checkin_token": uuid(), "credential": text(80)},
        "tests/events/test_unit_scope_wider_1_badges.py::"
        "test_the_persons_own_code_prints_one_badge_with_the_printed_parts_only",
        args={"desk": Use("badge_desk")}, extra=badge_code, only_extra=True),
    Row("member-ticket-transfer-accept", "POST", {
        "custom_answers": bag(200), "form_payload": bag(200), "host_waiver_id": whole(1, BIG),
        "host_waiver_version": text(64), "host_waiver_accepted": flag()},
        "tests/events/test_member_tickets_ef2.py::"
        "test_a_transfer_link_answers_an_unknown_or_used_token_alike_and_takes_the_right_holder", hit=4, ok=201,
        audit="event.ticket_transferred"),
]
EVENT_KEYS = [
    Row("admin-event-check-in-station-rotate", "POST", {"create_only": flag()},
        "tests/events/test_checkin_states_evc.py::test_the_station_pin_rotates_in_every_event_state",
        args={"status": "published"}, audit="event.station_pin_rotated", unknown=True),
    Row("events-programme-admin-shift-signup-no-show", "POST", {
        **COMMAND, "occurred_at": when(), "break_minutes": whole(0, 1440), "reason": text(2000)},
        "tests/events/test_shift_no_show_b01.py::test_staff_record_a_no_show_only_after_the_shift_ends", hit=2,
        args={"status": "published"}, accept={"reason": "x" * 2000}, unknown=True, fields_key="fields",
        extra=key_is_the_operation, audit="event.programme.shift.no_show"),
    Row("price-drop-open-item-settle", "POST", {
        "registration_id": whole(1, req=True), "payment_id": whole(1, req=True), "amount": money(13, 3, req=True)},
        "tests/flows/test_d11_writes_g.py::test_a_finance_approver_settles_an_open_price_drop_item_once", hit=2, ok=204,
        audit="pricing.price_drop_uncovered_settled"),
]
ANSWERS = [
    Row("member-event-registration-answers", "PATCH", {
        "custom_answers": bag(200, null=True), "answers": bag(200, null=True), "form": bag(100), "derivations": bag(200),
        "save_choices": bag(200), "saved_detail_versions": bag(200), "operation_id": uuid(), "event_date_revision": whole(1)},
        "tests/events/test_registration_answer_edit_v2.py::test_the_member_corrects_their_own_answers_and_nobody_elses",
        audit="event.registration_answers_edited", unknown=True),
]
MOVES = [
    Row("tenant-migration-source-force-reopen", "POST", {"confirm": text(255, req=True)},
        "tests/tenant_migration/test_move_undo.py::test_a_dead_target_is_undone_by_name_and_recent_sign_in", hit=3, ok=204,
        audit="tenant_migration.source_reopened_without_receipt", extra=typed_name),
    Row("tenant-migration-source-pause", "POST", {"confirm": text(255, req=True), "fencing_token": whole(0, req=True)},
        "tests/tenant_migration/test_source_pause.py::test_an_unused_pause_ends_on_request", hit=4,
        audit="tenant_migration.source_pause_ended", extra=typed_name),
]
REPORTS = [
    Row(name, "POST", SUBJECT, _REPORTS, args={"surface": surface}, ok=202, audit="report.export_queued", query={},
        extra=subject_pair)
    for surface, name in (("tenant", "report-export-job"), ("platform", "platform-tenant-report-job"))
] + [
    Row("report-export-job-aggregate", "POST", {}, _REPORTS, args={"surface": "aggregate"}, ok=202,
        audit="report.export_queued", query={}, extra=no_subject_filters)
] + [
    Row(name, "POST", {"ticket": text(req=True)}, _REPORTS, args={"surface": surface}, audit="report.downloaded",
        extra=download_ticket, only_extra=True)
    for surface, name in (("tenant", "report-export-job-download"), ("platform", "platform-tenant-report-download"),
                          ("aggregate", "report-export-job-download-aggregate"))
]
AREAS = ("inventory", "machines", "events", "bookings", "membership", "payments", "reports", "chat")
STAFF = [
    *REPORTS,
    Row("admin-machine-required-quiz", "PATCH", {"quiz_id": whole(1, BIG, req=True, null=True)},
        "tests/fork_parity/test_lim_h2_quiz.py::"
        "test_pass_required_for_an_open_machine_and_type_without_another_eligible_machine", hit=2,
        audit="machine.required_quiz_changed"),
    Row("admin-presence-my-screen-privacy", "PATCH", {"hidden_from_screens": flag(req=True)},
        "tests/fork_parity/test_lim_h1_screen_privacy.py::"
        "test_staff_can_hide_their_check_in_from_screens_and_counts_without_hiding_it_from_staff", hit=4,
        audit="presence.preference_updated", unknown=True),
    Row("admin-issue-start", "POST", {}, _WRITES + "test_issue_start_moves_the_issue_and_audits_once", hit=3,
        audit="repair.started", unknown=True),
    Row("admin-machine-access-revoke", "POST", {"reason": text(500, req=True)},
        "tests/machines/test_persona_fx_machines_access.py::"
        "test_revoke_with_a_live_session_stops_it_and_audits_the_reason", audit="machine_access.revoked",
        accept={"reason": "x" * 500}),
    Row("admin-machine-job-queue-now", "POST", {"free_reason": text(500, blank=True)},
        _WRITES + "test_queue_now_queues_a_free_approved_job_and_audits_the_staff_member",
        audit="machine_service.prepaid_queued"),
    Row("admin-machine-service-request-reprint", "POST", {"fault": choice("space", "member", blank=True)},
        "tests/machines/test_reprint_quota_creators_cx7.py::"
        "test_reprint_http_max_then_max_plus_one_has_exact_error_and_no_child",
        args={"key": "machine_service_open", "surface": "browser"}, audit="machine_service.reprint_created"),
    Row("admin-maintenance-schedule-deactivate", "POST", {},
        "tests/maintenance/test_maintenance_closed_states_gmach3.py::"
        "test_deactivating_twice_is_an_idempotent_200_with_one_audit_row", audit="maintenance.schedule_deactivated",
        unknown=True),
    Row("hardware_requests:staff-send-reminders", "POST", {"request_ids": many(whole(1, BIG), 1, 50, req=True)},
        "tests/hardware_requests/test_manual_reminders_fx_lending.py::test_staff_remind_three_loans_once_per_day",
        audit="request.return_reminder_attempted", audits=3),
    Row("admin-makerspace-setup-areas", "POST", {
        "areas": many(choice(*AREAS), hi=8, req=True), "shown": many(choice(*AREAS), hi=8), "confirm_staff_limits": flag(),
        "staff_limits_shown": nested({"units": many(text(500, blank=True), hi=5000),
                                      "groupings": many(text(500, blank=True), hi=5000)})},
        "tests/makerspaces/test_setup_areas_web.py::test_ticking_membership_equals_the_installer",
        audit="makerspace.setup_areas_applied"),
    Row("admin-machine-service-public-printer-queue", "POST", {"enabled": flag()},
        "tests/fork_parity/test_fx_h_machine_money.py::test_t9_printer_queue_setup_creates_or_activates_once",
        args={"existing": False}, audit="machine_service_queue.public_queue_changed"),
    Row("admin-staff-card-print-face", "POST", CARDS,
        "tests/admin_api/test_route_successes_d11.py::test_a_recorded_staff_card_print_counts_once_and_is_audited", ok=204,
        audit="staff_card.printed", extra=each_card_once),
    Row("admin-platform-hosting-invoice-extra-refund", "POST", {"reference": text(200, req=True)},
        _PLATFORM + "test_an_extra_hosting_payment_is_refunded_over_the_route", args={"world": Use("hosting_world")},
        audit="managed_hosting.invoice_extra_payment_refunded"),
    Row("report-schedule-take-over", "POST", {
        "recipient_emails": many(text(254, kind="email"), hi=100), "recipient_roles": many(text(80, kind="slug"), hi=20),
        "recipient_actions": many(text(80), hi=20), "destination": whole(1, BIG, null=True)},
        _PLATFORM + "test_a_whole_space_manager_takes_over_a_schedule_over_the_route", audit="report_schedule.taken_over"),
    Row("admin-module-purge", "POST", {"key": text(64, req=True), "confirm": text(64, req=True)},
        "tests/fork_parity/test_lim_h3_modules.py::"
        "test_module_purge_counts_cascades_and_only_deletes_after_superadmin_confirmation", hit=3,
        audit="makerspace.module_purged"),
    Row("devices:admin-printer-job-apply", "POST", {"waive_material": flag()},
        _WRITES + "test_printer_job_apply_over_http_applies_a_reviewed_report_once", hit=4,
        audit="devices.printer_result_applied", unknown=True),
    Row("qr-print-batch-items-bulk", "POST", {"product_ids": many(whole(1, BIG), 1, 200, req=True)},
        "tests/operations/test_persona_fx_lending_labels.py::test_thirty_selected_items_join_a_batch_in_one_call", ok=201,
        audit="qr_print_batch.item_saved"),
    Row("hardware_requests:request-declare-lost", "POST", {
        "reason": choice("not_returned", "reported_lost", "stolen", "other", req=True), "remark": text(1000, req=True),
        "item_ids": many(whole(1, BIG), 1, 200)},
        "tests/hardware_requests/test_flow_lend_states.py::"
        "test_a_staff_route_acts_only_in_its_allowed_statuses_and_refuses_the_rest_without_writing",
        args={"name": "request-declare-lost", "state": "issued"}, audit="request.closed_with_issue",
        accept={"remark": "x" * 1000}),
]
MEMBER_CARD = Row(
    "admin-member-card-print-face", "POST", CARDS,
    "tests/fork_parity/test_fx_o_member_screens.py::test_desk_print_faces_are_reads_and_the_record_call_is_idempotent",
    ok=204, audit="member_card.printed", extra=each_card_once)
TERM_CANCEL = Row(
    "admin-membership-term-cancel", "POST", {"credit_review": nested({
        "credit_ids": many(whole(1, BIG), req=True), "currency": text(kind="regex", sample="eur")})},
    "tests/makerspaces/test_membership_plan_remaining.py::test_plan_create_patch_and_term_cancel_record_audits",
    audit="membership.term_cancelled", extra=credits_need_a_currency)
