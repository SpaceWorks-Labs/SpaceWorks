"""D01 rows for the account and membership writes, and the register of every row. From the serializers and views."""
from tests.census.http_rows_spec_census_D01 import Row, Use, flag, money, text
from tests.census.http_rows_staff_census_D01 import (
    ANSWERS, EVENT_KEYS, EVENTS, MEMBER_CARD, MOVES, STAFF, TERM_CANCEL)

_ADMISSION = "tests/makerspaces/test_membership_admission_review.py::"
_GUARDIAN = "tests/makerspaces/test_guardian_link_http_screens07.py::"
_EXPORT = "tests/data_export/test_staff_prepared_export.py::"
_EMAIL = "tests/accounts/test_email_change_2263.py::test_the_address_moves_on_confirmation_and_every_session_ends"

PEOPLE = [
    MEMBER_CARD, TERM_CANCEL,
    Row("admin-member-data-export", "POST", {"reason": text(500, req=True)},
        _EXPORT + "test_the_prepared_file_is_the_members_own_and_only_theirs", hit=2, ok=202,
        args={"desk": Use("export_desk")}, audit="subject_export.prepared_by_staff", accept={"reason": "x" * 500}),
    Row("admin-member-erasure-record", "POST", {"reason": text(500, req=True)},
        _EXPORT + "test_a_recorded_erasure_waits_in_the_same_queue", hit=2, ok=201,
        args={"desk": Use("export_desk")}, audit="membership.erasure_recorded", accept={"reason": "x" * 500}),
    Row("admin-minor-clear", "POST", {"record_version": text(80)},
        "tests/makerspaces/test_flow_member_minors_http_gmem3.py::"
        "test_clearing_a_minor_is_200_once_and_a_second_clear_is_idempotent_with_one_audit_row",
        audit="membership.minor_cleared"),
    Row("admin-minor-guardian-link", "POST", {"record_version": text(80)},
        _GUARDIAN + "test_staff_send_the_link_again_and_the_old_one_ends", args={"mails": Use("guardian_mails")},
        audit="membership.minor_guardian_link_resent"),
    # Without a working link a stranger is answered 404 before the body is read, so the bodies are refused on the
    # repeat call of the connected guardian (the third request), which writes no second audit row.
    Row("member-guardian-consents", "POST", {"token": text(512, req=True)},
        _GUARDIAN + "test_the_link_connects_the_right_account_once_and_the_guardian_signs", hit=3,
        args={"mails": Use("guardian_mails")}, audit="membership.minor_guardian_linked", audits=0),
    Row("auth-email-change", "POST", {"email": text(254, req=True, kind="email")}, _EMAIL,
        audit="auth.email_change_requested"),
    Row("auth-email-change-confirm", "POST", {"token": text(1024, req=True)}, _EMAIL, audit="auth.email_changed"),
    Row("auth-security-alerts-sign-in", "POST", {"sign_in_token": text(128, req=True)},
        "tests/flows/test_flow_b01r2_routes.py::test_a_security_sign_in_link_starts_one_session_only",
        audit="auth.sign_in_link_used"),
    Row("auth-walk-in-contact-confirm", "POST", {"token": text(1024, req=True)},
        "tests/accounts/test_walk_in_contact_f1.py::"
        "test_a_walk_in_confirms_once_and_loan_mail_then_reaches_that_address_only",
        args={"mails": Use("walk_in_mails")}, audit="member.walk_in_contact_confirmed"),
    Row("member-admission-vouch", "POST", {"confirm": flag()},
        _ADMISSION + "test_vouch_http_scopes_local_member_and_refuses_foreign_or_revoked_member", hit=6,
        audit="membership.vouched"),
    Row("member-guest-invitation-accept", "POST", {
        "amount": money(12, 3, 0), "currency": text(3, blank=True), "product_name": text(200, blank=True)},
        "tests/makerspaces/test_guest_staff_invites_2292.py::test_the_pass_exists_only_after_the_person_accepts",
        args={"world": Use("staff_guest_world")}, audit="membership.guest_invite_accepted"),
    Row("member-sponsored-invite-withdraw", "POST", {"email": text(254, req=True, kind="email")},
        "tests/makerspaces/test_guest_invites_2290.py::test_taking_back_answers_the_same_and_frees_the_place", ok=202,
        args={"world": Use("sponsored_guest_world"), "kind": "known"}, audit="membership.guest_invite_withdrawn"),
    Row("member-waiver-accept", "POST", {"version": text(64, blank=True, null=True)},
        "tests/makerspaces/test_membership_waiver_remaining.py::"
        "test_publish_supersedes_once_duplicate_version_refuses_and_acceptance_audits_current_version",
        audit="membership.waiver_accepted"),
    Row("public-hosting-request-resend-confirmation", "POST", {"token": text(200, req=True)},
        "tests/fork_parity/test_lim_h1_hosting.py::"
        "test_expired_confirmation_rotates_and_emails_only_the_original_address", ok=202,
        audit="hosting_request.link_resent"),
]

# Which test module runs which rows: a module holds only rows whose automatic fixtures may be active together.
GROUPS = {"events": EVENTS, "event_keys": EVENT_KEYS, "answers": ANSWERS, "moves": MOVES, "staff": STAFF, "people": PEOPLE}
ROWS = {(row.name, row.method): row for rows in GROUPS.values() for row in rows}
assert len(ROWS) == sum(map(len, GROUPS.values())), "two rows for one route"
