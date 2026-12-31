"""Decisions 2406 and 2408: whoever acts for somebody else never reads that person's reason, unless they manage members.

The guard follows the errors themselves (`personal_refusal_scan`): a new raise, a new helper around one and a new call
for another person are all found. Each finding must be masked, or be named here with the reason why it is right.
"""
import textwrap
from pathlib import Path

import pytest

from apps.hardware_requests import lending_privacy as privacy
from tests.hardware_requests.personal_refusal_scan import Scan

APPS = Path(__file__).resolve().parents[2] / "apps"
ERRORS = {error.__name__ for error in privacy._BORROWER_REFUSALS}

OWN = "the person acts for themself"
MANAGERS = "only whoever manages members gets here"
RECORD = "the staff side is masked inside; what is left concerns the person's own booking or session"
KIOSK = "the member stands at the kiosk and reads about themself"
PASS_END = "says only that an on-site pass ends the loan, which the desk already sees"
GATE = "an issue gate, reached through a table; the issue commands mask it (`test_borrower_refusal_guard`)"
PREFLIGHT = "the person's own registration or order; the staff branch calls the masked check"

# (file, function, the check it calls) -> why the exact text is right there.
EXACT = {
    ("accounts/admin_staff_lifecycle.py", "enable_account", "enable_account"): "platform administrators only",
    ("accounts/views_platform_accounts.py", "post", "enable_account"): "platform administrators only",
    ("admin_api/services_staff.py", "attach_staff_membership", "_activate_membership"): MANAGERS,
    ("admin_api/views_community_volunteer.py", "post", "log_staff_hours"): MANAGERS,
    ("admin_api/views_guest_passes.py", "post", "issue_staff_pass"): MANAGERS,
    ("admin_api/views_machine_sessions.py", "post", "start"): RECORD,
    ("bookings/services_staff_edit.py", "move_locked_booking", "require"): "the owner moves their own booking",
    ("bookings/views_admin_booking_create.py", "_create", "create_booking"): RECORD,
    ("bookings/views_feed.py", "get", "require_active_account"): "the person's own calendar link",
    ("bookings/views_organization_booking.py", "post", "book_for_organization"): RECORD,
    ("devices/services_adapter_kiosk.py", "_handover", "_handover_receipt"): KIOSK,
    ("devices/services_adapter_kiosk.py", "_handover", "admit_kiosk_issue"): KIOSK,
    ("devices/services_adapter_kiosk.py", "evidence", "admit_self_checkout"): KIOSK,
    ("devices/services_adapter_kiosk.py", "issue", "checkout_tool"): KIOSK,
    ("devices/services_adapter_kiosk.py", "return_", "return_tool"): KIOSK,
    ("devices/services_adapter_sessions.py", "start", "start"): KIOSK,
    ("events/booking_decision_replacement.py", "replace_linked", "replace_booking"): RECORD,
    ("events/certificates/notifications.py", "document_for_recipient", "require_read"): "the recipient's own document",
    ("events/certificates/notifications.py", "eligible", "require_read"): "a refusal only withholds the notice",
    ("events/contracts/certificate_registration.py", "role_eligible", "active_member"):
        "says only that the account is unavailable, as a certificate for a registration does",
    ("events/contributions/certificate_subjects.py", "resolve", "active_member"):
        "says only that the account is unavailable, as a certificate for a registration does",
    ("events/machine_booking_links.py", "replace_machine_link", "replace_booking"): RECORD,
    ("events/mentoring/assignment_workflow.py", "preview", "mentor_for"): "a refused mentor is left out, not named",
    ("events/mentoring/notifications.py", "recipients", "mentor_for"): "a refused mentor is left out, nobody is told",
    ("events/services_capability_rules.py", "_role_subject", "require_owner"): "the owner of the application",
    ("events/services_preflight.py", "preflight", "require_orderable"): PREFLIGHT,
    ("events/services_preflight.py", "preflight", "require_registration_access"): PREFLIGHT,
    ("events/staged_forms/upload_jobs.py", "revalidate", "require_active_principal"): "a job, for the uploader",
    ("events/views_admin_registrations.py", "post", "register"): "the staff side is masked inside",
    ("events/views_calendar_feeds_r2.py", "get", "_in_good_standing"): "the person's own calendar link",
    ("hardware_requests/borrower_demands.py", "_demands", "admit_handout_borrower"): "turned into neutral demands",
    ("hardware_requests/borrower_demands.py", "_demands", "require_active_borrower"): "turned into neutral demands",
    ("hardware_requests/borrower_demands.py", "_demands", "require_handout_items"): "turned into neutral demands",
    ("hardware_requests/borrower_demands.py", "unmet_issue_demands", "_account_checks"): "turned into neutral demands",
    ("hardware_requests/borrower_demands.py", "unmet_issue_demands", "require_handout_items"):
        "turned into neutral demands",
    ("hardware_requests/direct_loan_due_views.py", "get", "handout_due"): PASS_END,
    ("hardware_requests/guest_lending.py", "guest_issue_pass", "require_guest_waiver"): GATE,
    ("hardware_requests/issue_blocks.py", "_overdue", "require_no_overdue_block"): GATE,
    ("hardware_requests/handover_workflow.py", "issue_request", "cap_due"): PASS_END,
    ("hardware_requests/handover_workflow.py", "set_return_due", "cap_due"): PASS_END,
    ("hardware_requests/renewal_workflow.py", "renew_loan", "cap_due"): PASS_END,
    ("hardware_requests/kiosk_online_commands.py", "_direct_handout", "issue_direct_loan"):
        "reached through a table; `execute` and the replay mask it",
    ("hardware_requests/request_workflow.py", "submit_request", "lock_obligation_owner"): OWN,
    ("machines/views_jobs_member.py", "post", "resubmit"): OWN,
    ("makerspaces/guest_pass_staff_invites.py", "accept", "issue_staff_pass"): OWN,
    ("makerspaces/guest_pass_staff_invites.py", "accept", "_require_sponsor"): "answers only that the invitation ended",
    ("makerspaces/membership_admission.py", "advance", "lock_obligation_owner"): MANAGERS,
    ("makerspaces/membership_admission.py", "approve_request", "lock_obligation_owner"): MANAGERS,
    ("makerspaces/membership_admission_payments.py", "activate_admission", "_activate_membership"): MANAGERS,
    ("makerspaces/membership_admission_payments.py", "charge_admission", "lock_obligation_owner"): MANAGERS,
    ("makerspaces/membership_plan_services.py", "create_term", "lock_obligation_owner"): MANAGERS,
    ("makerspaces/volunteer_hours.py", "review_entry", "_refuse_self_approval"): MANAGERS,
    ("makerspaces/walk_in_services.py", "_create_walk_in_guest", "issue_staff_pass"): "a record made just now",
    ("makerspaces/walk_in_services.py", "create_walk_in_member", "_activate_membership"): "a record made just now",
    ("presence/views_staff.py", "post", "staff_check_in"): MANAGERS,
    ("shop/checkout.py", "place_online_order", "require"): OWN,
}


@pytest.fixture(scope="module")
def scan():
    return Scan(APPS, ERRORS)


def test_no_reason_about_another_person_leaves_without_a_mask(scan):
    found = {(file, function, check) for file, function, check, _ in scan.findings}
    assert found - set(EXACT) == set()
    assert set(EXACT) - found == set(), "no longer needed; remove the line"


def test_a_mask_recognises_every_refusal_for_account_standing_it_stands_around(scan):
    assert scan.unrecognised() == set()


BASE = """
    from apps.x.errors import MembershipPaused
    from apps.hardware_requests.lending_privacy import about_person, private_refusals

    def _paused(member):
        raise MembershipPaused()
"""
CASES = {
    "a new raise": ("""
        def rule(member):
            raise MembershipPaused()
        def accept(row, actor):
            rule(row.member)
    """, {("accept", "rule")}),
    "a marked error": ("""
        def rule(member):
            raise about_person(ValueError(), "account_inactive")
        def accept(row, actor):
            rule(row.member)
    """, {("accept", "rule")}),
    "a helper around a helper": ("""
        def rule(member, day):
            _paused(member=member)
        def accept(row, actor):
            who = row.member
            rule(who, 1)
    """, {("accept", "rule")}),
    "a mask": ("""
        def accept(row, actor):
            with private_refusals(actor, 1, row.member_id):
                _paused(row.member)
    """, set()),
    "a call after the mask": ("""
        def accept(row, actor):
            with private_refusals(actor, 1, row.member_id):
                pass
            _paused(row.member)
    """, {("accept", "_paused")}),
    "the person themself": ("""
        def accept(request, actor):
            _paused(request.user)
            _paused(actor)
    """, set()),
}


@pytest.mark.parametrize("case", CASES)
def test_the_scan_finds_a_new_place(tmp_path, case):
    body, expected = CASES[case]
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "flow.py").write_text(textwrap.dedent(BASE) + textwrap.dedent(body), encoding="utf-8")
    found = Scan(tmp_path, {"MembershipPaused"}).findings
    assert {(function, check) for _, function, check, _ in found} == expected


@pytest.mark.parametrize("raised, count", [
    ('ValueError("account_inactive")', 1), ('about_person(ValueError(), "account_inactive")', 0)])
@pytest.mark.parametrize("standing", [
    'member.access_status != "active"', "not MakerspaceMembership.objects.filter(user=member).exists()"])
def test_the_scan_finds_a_refusal_the_mask_would_let_through(tmp_path, standing, raised, count):
    (tmp_path / "flow.py").write_text(textwrap.dedent(BASE) + textwrap.dedent(f"""
        def rule(member):
            if {standing}:
                allowed = None
                if allowed is None:
                    raise {raised}
        def accept(row, actor):
            with private_refusals(actor, 1, row.member_id):
                rule(row.member)
    """), encoding="utf-8")
    assert len(Scan(tmp_path, {"MembershipPaused"}).unrecognised()) == count
