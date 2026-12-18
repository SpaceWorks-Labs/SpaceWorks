"""Decision 975 (JOIN-B): tenant-dump field snapshot, authority and uniqueness for tests (quizzes).

Everything travels with the space (data_export `classification_join_b`); foreign keys remap like any other. A test and
its versions are preserved as written; attempts keep their answers only for full tenant identities (stub-linked
personal answers never travel, as for `MemberAnswer`).
"""
# Kept literal (not imported from data_export): the dump snapshot is a pinned, independent record.
_FIELDS = {
    "forms_quiz.FormVersion": "id makerspace form_key revision schema created_by created_at",
    "forms_quiz.Quiz": "id makerspace title description schema revision created_by archived_at created_at updated_at",
    "forms_quiz.QuizAttempt": ("id makerspace quiz membership number quiz_revision operation_id operation_digest answers result status "
                               "submitted_at graded_at graded_by"),
}
PROJECTED_LABELS = frozenset(_FIELDS)
FIELD_NAMES = {label: frozenset(names.split()) for label, names in _FIELDS.items()}


def authority_entries(authority, disposition):
    keep = disposition.PRESERVE

    def same(label, names, how, reason):
        return tuple(((label, name), authority(how, reason)) for name in names.split())

    own = "The space's own test; the target's switches decide whether members can take it."
    return (
        *same("forms_quiz.FormVersion", "form_key revision schema created_at", keep, own),
        *same("forms_quiz.Quiz", "title description schema revision archived_at created_at updated_at", keep, own),
        *same("forms_quiz.QuizAttempt", "number quiz_revision result status submitted_at graded_at", keep,
              "A member's graded attempt travels with their membership."),
        *same("forms_quiz.QuizAttempt", "answers", (keep, disposition.DROP),
              "Full tenant identities retain their answers; stub-linked personal answers do not travel."),
    )


def unique_rules(remap, policy):
    return {
        # FormVersion's revision key includes the makerspace column, so the guard treats it as tenant-scoped.
        ("forms_quiz.QuizAttempt", "uniq_quiz_attempt_number"): policy(
            remap, "Keyed on remapped quiz and membership references; duplicate tuples refuse."),
        ("forms_quiz.QuizAttempt", "uniq_quiz_attempt_operation"): policy(
            remap, "Quiz and membership references remap. The source operation key is omitted, so imported attempts use null."),
    }
