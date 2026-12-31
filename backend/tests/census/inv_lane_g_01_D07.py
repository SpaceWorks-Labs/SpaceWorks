"""D07 inventory lane G, part 1: first half of the 27 December missing list, plus two unproven request id reads.

`CASES` is the single source: `test_inv_lane_g_01_D07` runs one probe per entry and the guard exports are derived
from it. Importing this module touches no database.
"""
TEST = "tests/census/test_inv_lane_g_01_D07.py::test_foreign_answers_like_missing"
_A = "/api/v1/admin/makerspaces/<int:makerspace_id>"
_M = "/api/v1/member/makerspaces/<int:makerspace_id>"
_P = "/api/v1/admin/events/<int:pk>/sponsors/"


def _case(name, method, path, *selectors, scalar=()):
    return {"name": name, "method": method, "path": path, "selectors": selectors, "scalar": list(scalar)}


# case id -> the operation it drives, the path slots it proves and the request id reads it executes
CASES = {
    "minor-list-id": _case("admin-minors", "GET", _A + "/minors",
                           scalar=[("apps/admin_api/views_community_minors.py", 128, "id")]),
    "join-prefill-registration": _case("member-join-prefill", "GET", _M + "/join-prefill",
                                       scalar=[("apps/makerspaces/views_community_member.py", 195, "registration_id")]),
    "join-prefill-guest-pass": _case("member-join-prefill", "GET", _M + "/join-prefill",
                                     scalar=[("apps/makerspaces/views_community_member.py", 196, "guest_pass_id")]),
    "seat-give-back": _case("admin-event-order-seat-give-back", "POST",
                            "/api/v1/admin/event-orders/<int:pk>/seats/<int:seat_id>/give-back/", "seat_id"),
    "staff-claims": _case("admin-event-reimbursement-staff-claim", "GET",
                          "/api/v1/admin/events/<int:pk>/reimbursements/staff-claims/", "pk"),
    "invitation-withdraw": _case("admin-guest-invitation-withdraw", "POST",
                                 _A + "/guest-passes/invitations/<int:invitation_id>/withdraw", "invitation_id"),
    "operator-delete": _case("admin-machine-operator-detail", "DELETE",
                             "/api/v1/admin/machines/<int:pk>/operators/<int:user_pk>", "user_pk"),
    "data-export-read": _case("admin-member-data-export", "GET", _A + "/members/<int:user_id>/data-export", "user_id"),
    "data-export-start": _case("admin-member-data-export", "POST", _A + "/members/<int:user_id>/data-export", "user_id"),
    "erasure-record": _case("admin-member-erasure-record", "POST",
                            _A + "/members/<int:user_id>/erasure-request", "user_id"),
    "guardian-link": _case("admin-minor-guardian-link", "POST",
                           _A + "/minors/<int:profile_id>/guardian-link", "profile_id"),
    "quiz-export": _case("admin-quiz-attempts-export", "GET", _A + "/quizzes/<int:pk>/attempts/export", "pk"),
    "showcase-hide": _case("admin-showcase-hide", "GET", _A + "/showcase/hides/<int:pk>", "pk"),
    "sponsor-event-options": _case("admin-sponsor-charge-event-options", "GET",
                                   "/api/v1/admin/makerspace/<int:makerspace_id>/sponsors/<int:pk>/charges/event-options",
                                   "pk"),
    "sponsors-list-read": _case("events-programme-admin-sponsors-list", "GET", _P, "pk"),
    "sponsors-list-create": _case("events-programme-admin-sponsors-list", "POST", _P, "pk"),
    "sponsor-read": _case("events-programme-admin-sponsors-detail", "GET", _P + "<int:sponsor_id>/", "pk", "sponsor_id"),
    "sponsor-change": _case("events-programme-admin-sponsors-detail", "PATCH", _P + "<int:sponsor_id>/", "pk",
                            "sponsor_id"),
    "sponsor-delete": _case("events-programme-admin-sponsors-detail", "DELETE", _P + "<int:sponsor_id>/", "pk",
                            "sponsor_id"),
    "answers-read": _case("member-event-registration-answers", "GET",
                          _M + "/event-registrations/<int:pk>/answers/", "makerspace_id", "pk"),
    "answers-change": _case("member-event-registration-answers", "PATCH",
                            _M + "/event-registrations/<int:pk>/answers/", "makerspace_id", "pk"),
    "guardian-leave": _case("member-guardian-leave", "POST",
                            _M + "/guardian-consents/<int:profile_id>/leave", "makerspace_id", "profile_id"),
    "invitation-list": _case("member-guest-invitations", "GET", _M + "/guest-passes/invitations", "makerspace_id"),
    "invitation-accept": _case("member-guest-invitation-accept", "POST",
                               _M + "/guest-passes/invitations/<int:invitation_id>/accept",
                               "makerspace_id", "invitation_id"),
    "seat-claim-read": _case("member-order-seat-claim", "GET",
                             _M + "/orders/<int:order_id>/seats/<int:seat_id>/claim/",
                             "makerspace_id", "order_id", "seat_id"),
    "data-export-download": _case("admin-member-data-export-download", "POST",
                                  _A + "/members/<int:user_id>/data-export/<uuid:job_id>/download", "user_id", "job_id"),
    "walk-in-link": _case("admin-walk-in-account-link", "POST",
                          _A + "/walk-in-members/<int:user_id>/account-link", "user_id"),
    "guardian-claim": _case("member-guardian-consents", "POST", _M + "/guardian-consents", "makerspace_id"),
    "station-session": _case("event-check-in-station-session", "GET",
                             "/api/v1/event-checkin-stations/<uuid:public_token>/session/", "public_token"),
    "announcement-retry": _case("admin-platform-announcement-retry-email", "POST",
                                "/api/v1/admin/platform/announcements/<int:pk>/retry-email", "pk"),
    "extra-refund": _case("admin-platform-hosting-invoice-extra-refund", "POST",
                          "/api/v1/admin/platform/hosting-invoices/<int:pk>/refund-extra-payment", "pk"),
    "resend-link": _case("admin-platform-hosting-request-resend-link", "POST",
                         "/api/v1/admin/platform/hosting-requests/<int:pk>/resend-link", "pk"),
    "email-test": _case("admin-platform-email-test", "POST", "/api/v1/admin/platform/email-settings/test"),
    "email-change": _case("auth-email-change", "POST", "/api/v1/auth/email-change"),
    "email-change-confirm": _case("auth-email-change-confirm", "POST", "/api/v1/auth/email-change/confirm"),
    "security-sign-in": _case("auth-security-alerts-sign-in", "POST", "/api/v1/auth/security-alerts/sign-in"),
    "walk-in-contact": _case("auth-walk-in-contact-confirm", "POST", "/api/v1/auth/walk-in-contact/confirm"),
}


def _key(case):
    return (case["name"], case["method"], case["path"])


SOURCE_INPUT_HTTP_CASES = {read: f"{TEST}[{ident}]" for ident, case in CASES.items() for read in case["scalar"]}
SLOT_PAIRS = {(_key(case), selector) for case in CASES.values() for selector in case["selectors"]}
# The two id reads ride operations other inventories already cover.
OPERATION_KEYS = {_key(case) for case in CASES.values() if not case["scalar"]}
