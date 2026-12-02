"""JOIN-B: quiz/test mode of the form engine: answer key, points, pass mark, feedback, manual grading, key secrecy."""
import pytest
from django.core.exceptions import ValidationError as SchemaError

from apps.forms_schema import validate_form_schema, validate_submission
from apps.forms_schema.quiz import apply_manual_scores, grade, member_view, strip_for_member

OPTS = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}, {"id": "c", "label": "C"}]


def q(qid, kind, quiz=None, **extra):
    row = {"id": qid, "type": kind, "label": qid, "required": False, **extra}
    if quiz is not None:
        row["quiz"] = quiz
    return row


def make_quiz(**quiz):
    return {"schema_version": 2, "form_id": "safety", "revision": 1, "questions": [
        q("c1", "single_choice", {"points": 2, "correct": {"option_id": "b"}, "feedback_correct": "Yes",
                                  "feedback_incorrect": "Re-read the guard rule"}, options=OPTS),
        q("m1", "multi_choice", {"points": 2, "correct": {"option_ids": ["a", "c"]}}, options=OPTS),
        q("y1", "yes_no", {"points": 1, "correct": True}),
        q("n1", "number", {"points": 1, "correct": 10, "tolerance": 0.5}),
        q("t1", "short_text", {"points": 1, "correct": ["Eye Protection", "goggles"]}),
        q("s1", "linear_scale", {"points": 1, "correct": 5}, scale={"min": 1, "max": 5}),
        q("o1", "long_text", {"points": 2}),
        q("nick", "short_text"),
    ], "quiz": {"pass_mark_percent": 60, **quiz}}


ANSWERS = {"c1": {"option_id": "b"}, "m1": {"option_ids": ["c", "a"]}, "y1": True, "n1": 10.4,
           "t1": " goggles ", "s1": 5, "o1": "Because it is dangerous"}


def run(schema, answers):
    checked = validate_submission(schema=validate_form_schema(schema, context="quiz"),
                                  payload={"answers": answers}, context="quiz")
    return checked.schema, grade(checked.schema, checked.snapshot["answers"], set(checked.visible_question_ids))


def test_quiz_keys_only_exist_on_quiz_context():
    with pytest.raises(SchemaError):
        validate_form_schema(make_quiz())
    with pytest.raises(SchemaError):
        validate_form_schema(make_quiz(), context="stage")
    assert validate_form_schema(make_quiz(), context="quiz")["quiz"]["max_attempts"] is None


def test_quiz_context_requires_some_points():
    schema = {"schema_version": 2, "form_id": "f", "revision": 1, "questions": [q("a", "short_text")]}
    with pytest.raises(SchemaError):
        validate_form_schema(schema, context="quiz")


def test_perfect_attempt_waits_for_open_answer_then_passes():
    schema, result = run(make_quiz(), ANSWERS)
    assert result["status"] == "pending_review" and result["passed"] is None and result["percent"] is None
    assert result["pending_ids"] == ["o1"] and result["points"] == 8 and result["max_points"] == 10
    done = apply_manual_scores(schema, result, {"o1": 2})
    assert (done["status"], done["passed"], done["percent"]) == ("passed", True, 100.0)
    assert result["status"] == "pending_review"  # the original verdict is not mutated


def test_pass_mark_boundary_is_exact():
    schema, result = run(make_quiz(pass_mark_percent=80), ANSWERS)
    low = apply_manual_scores(schema, result, {"o1": 0})  # 8 / 10 = 80 percent exactly
    assert low["passed"] is True
    schema, result = run(make_quiz(pass_mark_percent=81), ANSWERS)
    assert apply_manual_scores(schema, result, {"o1": 0})["passed"] is False


def test_wrong_answers_fail_with_feedback():
    wrong = {**ANSWERS, "c1": {"option_id": "a"}, "m1": {"option_ids": ["a"]}, "y1": False, "n1": 11, "t1": "x", "s1": 1}
    schema, result = run(make_quiz(), wrong)
    done = apply_manual_scores(schema, result, {"o1": 1})
    assert done["passed"] is False and done["points"] == 1
    first = next(row for row in done["questions"] if row["id"] == "c1")
    assert first["status"] == "incorrect" and first["feedback"] == "Re-read the guard rule"


def test_multi_choice_is_all_or_nothing_and_short_text_ignores_case():
    _, result = run(make_quiz(), {**ANSWERS, "m1": {"option_ids": ["a", "b", "c"]}, "t1": "EYE PROTECTION"})
    rows = {row["id"]: row for row in result["questions"]}
    assert rows["m1"]["status"] == "incorrect" and rows["t1"]["status"] == "correct"


def test_unanswered_scores_zero_and_blank_open_answer_is_not_pending():
    schema, result = run(make_quiz(), {})
    assert result["status"] == "failed" and result["passed"] is False and result["pending_ids"] == []


def test_manual_grading_refusals():
    schema, result = run(make_quiz(), ANSWERS)
    for bad in ({}, {"c1": 1}, {"o1": 3}, {"o1": -1}, {"o1": True}, {"o1": "2"}, "x"):
        with pytest.raises(SchemaError):
            apply_manual_scores(schema, result, bad)


def test_hidden_questions_do_not_count_toward_the_total():
    schema = make_quiz()
    schema["questions"].insert(0, q("gate", "short_text"))
    schema["questions"][3]["show_if"] = {"field_id": "gate", "op": "eq", "value": "show"}  # y1
    _, result = run(schema, ANSWERS)
    assert result["max_points"] == 9


def test_answer_key_is_refused_when_unanswerable_or_missing():
    bad = [
        q("a", "single_choice", {"points": 1, "correct": {"option_id": "zzz"}}, options=OPTS),
        q("a", "single_choice", {"points": 1}, options=OPTS),
        q("a", "long_text", {"points": 1, "correct": "x"}),
        q("a", "short_text", {"points": 1, "correct": "not-a-list"}),
        q("a", "short_text", {"points": 1, "correct": ["x"], "tolerance": 1}),
        q("a", "number", {"points": -1, "correct": 1}),
        q("a", "number", {"points": 1, "correct": 1, "extra": 1}),
        q("a", "money", {"points": 1}, money={"currencies": ["USD"]}),
    ]
    for question in bad:
        schema = {"schema_version": 2, "form_id": "f", "revision": 1, "questions": [question, q("p", "yes_no", {"points": 1, "correct": True})]}
        with pytest.raises(SchemaError):
            validate_form_schema(schema, context="quiz")


@pytest.mark.parametrize("bad", [{"pass_mark_percent": 101}, {"pass_mark_percent": -1}, {"max_attempts": 0},
                                      {"max_attempts": 51}, {"show_results": "everything"}, {"unknown": 1},
                                      {"certification_type_id": 3}])
def test_form_level_quiz_settings_are_validated(bad):
    with pytest.raises(SchemaError):
        validate_form_schema(make_quiz(**bad), context="quiz")


def test_member_schema_never_carries_the_key_or_feedback():
    schema = validate_form_schema(make_quiz(), context="quiz")
    shown = strip_for_member(schema)
    text = repr(shown)
    assert "correct" not in text.replace("pass_mark", "") and "feedback" not in text
    assert shown["questions"][0]["quiz"] == {"points": 2}
    assert "correct" in repr(schema)  # the stored schema keeps it


def test_show_results_levels():
    schema, result = run(make_quiz(show_results="none"), ANSWERS)
    assert member_view(schema, result) == {"status": "pending_review", "passed": None}
    schema, result = run(make_quiz(show_results="score"), ANSWERS)
    assert "questions" not in member_view(schema, result) and member_view(schema, result)["points"] == 8
    schema, result = run(make_quiz(show_results="full"), ANSWERS)
    assert member_view(schema, result)["questions"][0]["correct"] == {"option_id": "b"}
