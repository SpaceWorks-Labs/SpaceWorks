"""D07 inventory lane A/E, reviewed NATIVE answers of staff routes whose `pk` is a CHILD object (CEN-AE; decision 1081(2)). No DB access.

On these routes the makerspace path segment is the caller's own space and `pk` is a row looked up INSIDE it, so a foreign row and a missing
row are both "no such row here": 404 not_found, identical (concealment). The shared probe's generic native expectation (a foreign-space
403) belongs to the makerspace selector, not to a child `pk`, so the reviewed pair is recorded here (same shape as lane E's lost-found
overrides). Each line cites the lookup. The browser half of every route passes the generic expectation and is not listed.
"""
_A = "/api/v1/admin/makerspace/<int:makerspace_id>/"
_S = "/api/v1/admin/makerspaces/<int:makerspace_id>/"
_NF = ((404, "not_found"), (404, "not_found"))
# (operation name, method, path, "file:line of the lookup")
ROUTES = (
    ("admin-consumable-equipment-sources", "GET", _A + "consumables/<int:pk>/equipment-sources", "apps/inventory/views_consumable_sources.py:86"),
    ("admin-consumable-use", "POST", _A + "consumables/<int:pk>/use", "apps/inventory/views_consumables.py:132"),
    ("admin-email-log-retry", "POST", _A + "email-logs/<int:pk>/retry", "apps/admin_api/views_email_logs.py:116"),
    ("admin-machine-type-detail", "PATCH", _A + "machine-types/<int:pk>", "apps/admin_api/views_machine_types.py:130"),
    ("admin-makerspace-archive-request-withdraw", "POST", _A + "archive-requests/<int:pk>/withdraw", "apps/admin_api/views_archive_requests.py:179"),
    ("admin-member-unit", "GET", _S + "member-units/<int:pk>", "apps/admin_api/views_member_units.py:43"),
    ("admin-member-unit", "PATCH", _S + "member-units/<int:pk>", "apps/admin_api/views_member_units.py:43"),
    ("admin-member-unit-archive", "POST", _S + "member-units/<int:pk>/archive", "apps/admin_api/views_member_units.py:43"),
    ("admin-member-unit-move", "POST", _S + "member-units/<int:pk>/move", "apps/admin_api/views_member_units.py:43"),
    ("admin-member-unit-restore", "POST", _S + "member-units/<int:pk>/restore", "apps/admin_api/views_member_units.py:43"),
    ("admin-membership-request-changes", "POST", _S + "join-requests/<int:pk>/request-changes", "apps/admin_api/views_member_register_bulk.py:82"),
    ("admin-membership-request-hold", "POST", _S + "join-requests/<int:pk>/hold", "apps/admin_api/views_join_hold.py:33"),
    ("admin-membership-request-unhold", "POST", _S + "join-requests/<int:pk>/unhold", "apps/admin_api/views_join_hold.py:33"),
    ("admin-quiz", "GET", _S + "quizzes/<int:pk>", "apps/forms_quiz/views_staff.py:35"),
    ("admin-quiz", "PATCH", _S + "quizzes/<int:pk>", "apps/forms_quiz/views_staff.py:35"),
    ("admin-quiz-archive", "DELETE", _S + "quizzes/<int:pk>/archive", "apps/forms_quiz/views_staff.py:35"),
    ("admin-quiz-archive", "POST", _S + "quizzes/<int:pk>/archive", "apps/forms_quiz/views_staff.py:35"),
    ("admin-quiz-attempts", "GET", _S + "quizzes/<int:pk>/attempts", "apps/forms_quiz/views_staff.py:35"),
    ("admin-quiz-results", "GET", _S + "quizzes/<int:pk>/results", "apps/forms_quiz/views_staff.py:35"),
    ("admin-quiz-versions", "GET", _S + "quizzes/<int:pk>/versions", "apps/forms_quiz/views_staff.py:35"),
    ("admin-lost-found-claim", "POST", _S + "lost-found/<int:pk>/claim", "apps/makerspaces/lost_found_services.py:45"),
    ("admin-lost-found-claim-decline", "POST", _S + "lost-found/<int:pk>/claim/decline", "apps/makerspaces/lost_found_services.py:45"),
    ("admin-quiz-version-diff", "GET", _S + "quizzes/<int:pk>/versions/diff", "apps/forms_quiz/views_staff.py:35"),
    ("hardware_requests:staff-request-cancel", "POST", _A + "requests/<int:pk>/cancel", "apps/hardware_requests/loan_depth_views.py:127"),
)
SLOT_ORACLE_OVERRIDES = {((name, method, path), "pk", "native"): (*_NF, cite) for name, method, path, cite in ROUTES}

# The retired certification-induction writers answer 410 before authentication or any lookup runs: identical for a foreign and a missing
# event, on both transports (apps/machines/retired.py:4-13).
_RETIRED = ((410, "certifications_retired"), (410, "certifications_retired"), "apps/machines/retired.py:4-13")
for _name, _method, _tail in (("admin-event-induction", "GET", "induction"), ("admin-event-induction", "POST", "induction"),
                              ("admin-event-induction-grant", "POST", "induction/grant")):
    for _transport in ("browser", "native"):
        SLOT_ORACLE_OVERRIDES[((_name, _method, _S + "events/<int:event_id>/" + _tail), "event_id", _transport)] = _RETIRED
