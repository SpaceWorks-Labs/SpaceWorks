"""Quiz / test mode of the form engine (JOIN-B, decision 975/9). Pure: no models, no request, no clock.

A quiz is an ordinary v2 form validated with `context="quiz"`. That context alone may carry the answer key, so a
test's correct answers can never ride along inside an event, application or claim form.

    form level      "quiz": {"pass_mark_percent": 0..100, "max_attempts": 1..50 | null,
                             "show_results": "none" | "score" | "full"}
                    (the certification a pass grants is a column of the hosting quiz, not part of the schema)
    question level  "quiz": {"points": 0..1000, "correct": <an answer in the question's own shape>,
                             "manual": bool, "tolerance": number (number questions only),
                             "feedback_correct": str, "feedback_incorrect": str}

`correct` is validated by the question's own answer normalizer, so a key can never be unanswerable. Short-text keys
are a list of accepted strings (case-insensitive). Open answers (`long_text`, or any question marked `manual`)
are graded by staff; until then the result is `pending_review` and carries no pass/fail verdict.
"""
from copy import deepcopy
from django.core.exceptions import ValidationError
from .profile_fields import ProfileValueError, text

SHOW_RESULTS = ("none", "score", "full")
MANUAL_ONLY = {"long_text"}
GRADABLE = {"single_choice", "dropdown", "multi_choice", "yes_no", "number", "short_text", "linear_scale",
            "rating", "time", "date", "grid_single", "grid_multi"}
_FORM_KEYS = {"pass_mark_percent", "max_attempts", "show_results"}
_Q_KEYS = {"points", "correct", "manual", "tolerance", "feedback_correct", "feedback_incorrect"}


def _fail(message, code="invalid_quiz"):
    raise ValidationError(message, code=code)


def _int(value, low, high, what):
    if type(value) is not int or not low <= value <= high:
        _fail(f"{what} must be a whole number from {low} to {high}.")
    return value


def normalize_form_quiz(schema, raw, context):
    if context != "quiz":
        _fail("Quiz settings are only available on tests.", "quiz_context_required")
    raw = {} if raw is None else raw
    if not isinstance(raw, dict) or set(raw) - _FORM_KEYS:
        _fail("Unknown quiz settings.")
    result = {"pass_mark_percent": _int(raw.get("pass_mark_percent", 70), 0, 100, "The pass mark"),
              "max_attempts": raw.get("max_attempts"), "show_results": raw.get("show_results", "score")}
    if result["max_attempts"] is not None:
        _int(result["max_attempts"], 1, 50, "Attempts")
    if result["show_results"] not in SHOW_RESULTS:
        _fail("Choose what members see after a test.")
    if not any(q.get("quiz", {}).get("points", 0) > 0 for q in schema["questions"]):
        _fail("Give at least one question points.")
    return result


def normalize_question_quiz(raw, question, context):
    if context != "quiz":
        _fail("Quiz settings are only available on tests.", "quiz_context_required")
    if not isinstance(raw, dict) or set(raw) - _Q_KEYS:
        _fail("Unknown question quiz settings.")
    kind = question["type"]
    points = _int(raw.get("points", 0), 0, 1000, "Points")
    manual = raw.get("manual", kind in MANUAL_ONLY)
    if type(manual) is not bool or (kind in MANUAL_ONLY and not manual):
        _fail("This question type is graded by staff.")
    if kind in {"age_at_event", "date_of_birth", "file", "money", "itinerary"} or (points and not manual and kind not in GRADABLE):
        _fail("This question type cannot carry points.")
    result = {"points": points}
    if manual:
        result["manual"] = True
        if "correct" in raw or "tolerance" in raw:
            _fail("An open answer has no answer key.")
    elif points:
        if "correct" not in raw:
            _fail("Set the correct answer.")
        result["correct"] = _key(question, raw["correct"])
    elif "correct" in raw:
        result["correct"] = _key(question, raw["correct"])
    if "tolerance" in raw:
        tol = raw["tolerance"]
        if kind != "number" or type(tol) not in (int, float) or not 0 <= tol <= 1e12 or tol != tol:
            _fail("Tolerance applies to number questions.")
        result["tolerance"] = tol
    for key in ("feedback_correct", "feedback_incorrect"):
        if key in raw:
            if not isinstance(raw[key], str):
                _fail("Feedback is text.")
            try:
                result[key] = text(raw[key], 500, blank=True)
            except ProfileValueError as exc:
                _fail(str(exc))
    return result


def _key(question, correct):
    from .answers_v2 import normalize_answer
    kind = question["type"]
    try:
        if kind == "short_text":
            if (not isinstance(correct, list) or not 1 <= len(correct) <= 20):
                _fail("List 1-20 accepted answers.")
            return [text(item, 500).casefold() for item in correct]
        return normalize_answer(question, correct)
    except ProfileValueError as exc:
        _fail(str(exc))


def _same(question, expected, given):
    kind = question["type"]
    if kind == "short_text":
        return isinstance(given, str) and given.strip().casefold() in expected
    if kind == "number":
        return abs(given - expected) <= question["quiz"].get("tolerance", 0)
    if kind == "multi_choice":
        return set(given["option_ids"]) == set(expected["option_ids"])
    if kind == "grid_multi":
        return {k: set(v) for k, v in given.items()} == {k: set(v) for k, v in expected.items()}
    return given == expected


def grade(schema, answers, visible_ids):
    """Score one attempt. `answers` is the validated snapshot's answer list; `visible_ids` the shown questions."""
    quiz, given = schema["quiz"], {row["id"]: row["value"] for row in answers if "value" in row}
    rows, total, pending = [], 0, []
    for question in schema["questions"]:
        qid, rule = question["id"], question.get("quiz", {})
        if qid not in visible_ids or not rule.get("points"):
            continue
        max_points = rule["points"]
        total += max_points
        row = {"id": qid, "max_points": max_points, "points": 0}
        if rule.get("manual"):
            row["status"] = "pending" if qid in given else "incorrect"
            if qid in given:
                pending.append(qid)
        elif qid in given and _same(question, rule["correct"], given[qid]):
            row.update(status="correct", points=max_points)
        else:
            row["status"] = "incorrect"
        message = rule.get("feedback_correct" if row["status"] == "correct" else "feedback_incorrect")
        if message and row["status"] != "pending":
            row["feedback"] = message
        rows.append(row)
    return _verdict(quiz, rows, total, pending)


def _verdict(quiz, rows, total, pending):
    earned = sum(row["points"] for row in rows)
    passed = None if pending else (total > 0 and earned * 100 >= quiz["pass_mark_percent"] * total)
    percent = None if pending or not total else round(earned * 100 / total, 2)
    return {"points": earned, "max_points": total, "percent": percent, "passed": passed,
            "status": "pending_review" if pending else ("passed" if passed else "failed"),
            "pending_ids": pending, "questions": rows}


def apply_manual_scores(schema, result, scores):
    """Staff award points to the pending open answers; returns a fresh verdict and never mutates `result`."""
    if not isinstance(scores, dict) or not scores or set(scores) - set(result["pending_ids"]):
        _fail("Grade only open answers awaiting review.", "invalid_grading")
    rows = deepcopy(result["questions"])
    for row in rows:
        if row["id"] in scores:
            points = _int(scores[row["id"]], 0, row["max_points"], "Awarded points")
            rule = next(q for q in schema["questions"] if q["id"] == row["id"])["quiz"]
            row.update(points=points, status="correct" if points == row["max_points"] else "incorrect")
            message = rule.get("feedback_correct" if row["status"] == "correct" else "feedback_incorrect")
            if message:
                row["feedback"] = message
    pending = [qid for qid in result["pending_ids"] if qid not in scores]
    return _verdict(schema["quiz"], rows, result["max_points"], pending)


def strip_for_member(schema):
    """The schema a test-taker receives: points and settings survive, the answer key and feedback never do."""
    clean = deepcopy(schema)
    for question in clean["questions"]:
        if "quiz" in question:
            question["quiz"] = {k: v for k, v in question["quiz"].items() if k in {"points", "manual"}}
    return clean


def member_view(schema, result):
    """What the member may see about an attempt, per the test's `show_results` setting."""
    level = schema["quiz"]["show_results"]
    view = {"status": result["status"], "passed": result["passed"]}
    if level != "none":
        view.update(points=result["points"], max_points=result["max_points"], percent=result["percent"])
    if level == "full":
        keyed = {q["id"]: q.get("quiz", {}) for q in schema["questions"]}
        view["questions"] = [{**row, "correct": keyed[row["id"]].get("correct")} for row in result["questions"]]
    return view
