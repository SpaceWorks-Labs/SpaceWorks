"""Edit-flow registry for the `forms_quiz` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-quiz-archive", "DELETE"): E(
        "Quiz",
        states={"live": ["tests/forms_quiz/test_flow_member_quiz_archive_states.py::test_archive_and_restore_are_idempotent_and_audit_only_real_changes"], "has_attempts": ["tests/forms_quiz/test_flow_member_quiz_edit_states.py::test_editing_an_archived_quiz_bumps_the_revision_without_reopening_it"], "archived": ["tests/forms_quiz/test_flow_member_quiz_archive_states.py::test_archive_and_restore_are_idempotent_and_audit_only_real_changes", "tests/forms_quiz/test_flow_member_quiz_edit_states.py::test_editing_an_archived_quiz_bumps_the_revision_without_reopening_it"]},
        roles=["tests/forms_quiz/test_quiz_endpoints.py::test_staff_refusals_and_switches"], tenancy=["tests/forms_quiz/test_quiz_endpoints.py::test_staff_refusals_and_switches"]),
    ("admin-quiz-archive", "POST"): E(
        "Quiz",
        states={"live": ["tests/forms_quiz/test_flow_member_quiz_archive_states.py::test_archive_and_restore_are_idempotent_and_audit_only_real_changes"], "has_attempts": ["tests/forms_quiz/test_flow_member_quiz_edit_states.py::test_archived_quiz_refuses_new_attempts_but_keeps_history"], "archived": ["tests/forms_quiz/test_flow_member_quiz_archive_states.py::test_archive_and_restore_are_idempotent_and_audit_only_real_changes"]},
        roles=["tests/forms_quiz/test_quiz_endpoints.py::test_staff_refusals_and_switches"], tenancy=["tests/forms_quiz/test_quiz_endpoints.py::test_staff_refusals_and_switches"]),
    ("admin-quiz-attempt-grade", "POST"): E(
        "Quiz",
        states={"has_attempts": ["tests/forms_quiz/test_quiz_endpoints.py::test_manual_grading_flow_and_results_summary", "tests/forms_quiz/test_flow_member_quiz_edit_states.py::test_pending_attempt_is_graded_against_its_own_revision_after_an_edit"],
                "archived": ["tests/forms_quiz/test_flow_member_quiz_archive_states.py::test_an_attempt_pending_review_can_still_be_graded_after_the_test_is_archived"]},
        roles=["tests/forms_quiz/test_quiz_endpoints.py::test_manual_grading_flow_and_results_summary"],
        tenancy=["tests/forms_quiz/test_quiz_endpoints.py::test_manual_grading_flow_and_results_summary"],
        na={"live": "Grading needs an attempt, so a test with no attempts has nothing to grade."}),
    ("admin-quiz-preview", "POST"): E(
        "Quiz",
        roles=["tests/forms_quiz/test_flow_member_quiz_archive_states.py::test_preview_uses_the_body_schema_and_reads_no_stored_test_and_needs_a_manager"],
        na={"live": "Preview validates the schema in the request body and reads no stored test.",
            "has_attempts": "Preview validates the schema in the request body and reads no stored test.",
            "archived": "Preview validates the schema in the request body and reads no stored test.",
            "tenancy": "No foreign id in the path; the makerspace is the caller's own scope."}),
    ("admin-quizzes", "POST"): E(
        "Quiz",
        roles=["tests/forms_quiz/test_quiz_endpoints.py::test_staff_refusals_and_switches"],
        na={"live": "Creating a test has no existing test state.", "has_attempts": "Creating a test has no existing test state.",
            "archived": "Creating a test has no existing test state.", "tenancy": "A collection create has no foreign id."}),
}
