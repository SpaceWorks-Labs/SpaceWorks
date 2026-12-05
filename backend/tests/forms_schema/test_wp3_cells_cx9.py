"""CX9 WP3 forms cells C1/C3/C4/C7: exact validation outcomes, limits, retained inputs, confidentiality.

Forms is a pure validation library, so every outcome below is the module's own typed contract: the legacy
``ValidationError`` messages, the v2 DRF error ``{code, detail, fields}`` envelope and ``FormContextConflict``
(409). Limits are the documented bounds (50 questions, 50 options, 200-char labels, 500/5000-char text).
"""
from copy import deepcopy

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError

from apps.forms_schema.sensitive_policy import project_answers, project_schema
from apps.forms_schema.submission import FormContextConflict, validate_submission
from apps.forms_schema.validation import validate_answers, validate_form_schema

SHA = "a" * 64


def legacy(question_id="contact", kind="short_text", **extra):
    return {"id": question_id, "label": "Contact", "type": kind, "options": [], "required": True, **extra}


def v2(questions, revision=1):
    return {"schema_version": 2, "form_id": "wp3", "revision": revision, "questions": questions}


def q2(qid, kind="short_text", **extra):
    return {"id": qid, "type": kind, "label": "Label " + qid, "required": False, **extra}


def code_of(exc):
    return str(exc.value.detail["code"])


# --- C1: exact validation outcomes (legacy negatives previously asserted only the exception type) ----------------

@pytest.mark.parametrize("schema,message", [
    ([legacy(extra="no")], "Question 1 (question): unknown keys: extra"),
    ([legacy("bad id")], "Question 1 (id): Use 1-64 letters, numbers, underscores, or hyphens."),
    ([legacy(), legacy()], "Question 2 (id): Question IDs must be unique."),
    ([legacy(label="   ")], "Question 1 (label): Must contain 1-200 characters."),
    ([legacy(kind="email")], "Question 1 (type): Unsupported question type."),
    ([legacy(required=1)], "Question 1 (required): Must be a JSON boolean."),
    ([legacy(options=["x"])], "Question 1 (options): Must be empty for this question type."),
    ([legacy(kind="single_choice", options=[])], "Question 1 (options): Must contain 1-50 choices."),
    ([legacy(kind="single_choice", options=["same", " same "])], "Question 1 (options): Choices must be unique."),
    # Contract (INTEGRATE-2, decided): any JSON object is a schema_version 2 candidate, so `{}` is refused as an unversioned v2
    # form; only a non-array, non-object value (here a string) gets the legacy "must be an array or null" message.
    ("not a list", "A custom form must be an array or null."),
    ({}, "Use schema_version 2."),
], ids=["unknown-key", "bad-id", "duplicate-id", "blank-label", "bad-type", "required-not-bool", "options-on-text",
        "choice-no-options", "duplicate-options", "not-an-array", "empty-object-is-v2"])
def test_c1_legacy_schema_errors_carry_the_exact_message(schema, message):
    with pytest.raises(DjangoValidationError) as raised:
        validate_form_schema(schema)
    assert raised.value.messages == [message]


@pytest.mark.parametrize("schema,answers,expected", [
    ([legacy()], {"contact": "ok", "extra": "secret"}, {"extra": "Unknown question ID."}),
    ([legacy()], {}, {"contact": "This question is required."}),
    ([legacy("day", "date")], {"day": "2026-02-30"}, {"day": "Must be a real calendar date."}),
    ([legacy("day", "date")], {"day": "30-02-2026"}, {"day": "Must be a date in YYYY-MM-DD format."}),
    ([legacy("count", "number")], {"count": True}, {"count": "Must be a finite number."}),
    ([legacy("count", "number")], {"count": "NaN"}, {"count": "Must be a finite number."}),
    ([legacy("pick", "single_choice", options=["A"])], {"pick": "B"}, {"pick": "Must be one of the configured choices."}),
    ([legacy("tools", "multi_choice", options=["A", "B"])], {"tools": ["A", "A"]}, {"tools": "Choices must not be repeated."}),
    ([legacy("tools", "multi_choice", options=["A", "B"])], {"tools": ["C"]}, {"tools": "Must contain only configured choices."}),
    ([legacy("ok", "yes_no")], {"ok": "maybe"}, {"ok": "Must be yes or no."}),
], ids=["unknown-id", "required", "impossible-date", "date-format", "bool-number", "nan-number", "bad-choice",
        "repeated-multi", "foreign-multi", "bad-yes-no"])
def test_c1_legacy_answer_errors_are_keyed_by_question_with_the_exact_message(schema, answers, expected):
    with pytest.raises(ValidationError) as raised:
        validate_answers(schema, answers)
    assert {k: str(v) for k, v in raised.value.detail["custom_answers"].items()} == expected


def test_c1_non_object_answers_have_a_single_typed_message():
    with pytest.raises(ValidationError) as raised:
        validate_answers(None, ["not", "an", "object"])
    # Contract (INTEGRATE-2, decided): DRF keeps a plain string under its key (it is not wrapped in a list), so the single
    # message is the value itself; clients read `custom_answers` as one string for this refusal.
    assert str(raised.value.detail["custom_answers"]) == "Must be an object or null."


@pytest.mark.parametrize("payload,schema,code,fields", [
    ({"answers": {"a": "x"}}, v2([q2("a", required=True), q2("b", required=True)]), "invalid_answer",
     {"b": ["This question is required."]}),
    ({"answers": {"zzz": "x"}}, v2([q2("a")]), "invalid_answer", {"zzz": ["Unknown question ID."]}),
    ({"answers": {"a": 7}}, v2([q2("a")]), "invalid_answer", {"a": ["Expected a string."]}),
    ({"answers": {"a": "x"}, "derivations": {"a": {}}}, v2([q2("a")]), "invalid_derivation",
     {"a": ["Only derived questions accept derivations."]}),
    ({"answers": {"n": "abc"}}, v2([q2("n", "number")]), "invalid_answer", {"n": ["Enter a finite number."]}),
    ({"answers": {"y": "yes"}}, v2([q2("y", "yes_no")]), "invalid_answer", {"y": ["Use a JSON boolean."]}),
], ids=["required", "unknown-id", "wrong-type", "derivation-on-plain", "bad-number", "string-for-bool"])
def test_c1_v2_submission_errors_use_one_typed_envelope(payload, schema, code, fields):
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=schema, payload=payload)
    assert code_of(raised) == code
    assert {k: [str(i) for i in v] for k, v in raised.value.detail["fields"].items()} == fields


def test_c1_stale_form_revision_is_a_409_conflict_that_names_the_current_revision():
    schema = v2([q2("a")], revision=3)
    with pytest.raises(FormContextConflict) as raised:
        validate_submission(schema=schema, payload={"form": {"schema_version": 2, "form_id": "wp3", "revision": 2},
                                                    "answers": {}})
    assert raised.value.status_code == 409
    assert str(raised.value.detail["code"]) == "form_revision_changed"
    # DRF stringifies every non-container detail value.
    assert {k: str(v) for k, v in raised.value.detail["form"].items()} == {
        "schema_version": "2", "form_id": "wp3", "revision": "3"}


# --- C3: the same schema and answers are retained; file resolvers never cross owners ---------------------------

def test_c3_validation_never_mutates_the_stored_schema_or_answers_and_is_repeatable():
    schema = v2([q2("a", required=True), q2("b", "yes_no")])
    answers = {"a": "  Ada  ", "b": True}
    before = deepcopy((schema, answers))
    first = validate_submission(schema=schema, payload={"answers": answers})
    second = validate_submission(schema=schema, payload={"answers": answers})
    assert (schema, answers) == before
    assert first.snapshot == second.snapshot
    assert first.snapshot == {"version": 2, "form_id": "wp3", "form_revision": 1, "answers": [
        {"id": "a", "label": "Label a", "type": "short_text", "value": "Ada"},
        {"id": "b", "label": "Label b", "type": "yes_no", "value": True}]}
    # Mutating a returned snapshot cannot corrupt the next one (consumer-safe copies).
    first.snapshot["answers"].clear()
    assert len(second.snapshot["answers"]) == 2


def test_c3_file_without_a_provider_or_with_a_refusing_resolver_is_unavailable_and_never_attaches():
    cfg = {"purpose": "stage_form_file", "max_files": 1, "max_bytes_each": 1024}
    schema = v2([q2("f", "file", file=cfg)])
    ref = {"asset_id": 7, "generation": 1, "sha256": SHA}
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=schema, payload={"answers": {"f": [ref]}}, context="stage", file_resolver=None)
    assert [str(i) for i in raised.value.detail["fields"]["f"]] == ["This form has no authorized file provider."]
    seen = []

    def refuse(**kwargs):
        seen.append(kwargs)
        return False

    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=schema, payload={"answers": {"f": [ref]}}, context="stage", file_resolver=refuse)
    assert [str(i) for i in raised.value.detail["fields"]["f"]] == ["This file is unavailable in the current form context."]
    assert [kw["reference"] for kw in seen] == [ref] and seen[0]["question"]["id"] == "f"


def test_c3_file_purpose_must_match_the_server_context():
    cfg = {"purpose": "reimbursement_receipt", "max_files": 1, "max_bytes_each": 1024}
    for context, code in ((None, "file_purpose_not_allowed"), ("stage", "file_purpose_not_allowed")):
        with pytest.raises(ValidationError) as raised:
            validate_submission(schema=v2([q2("f", "file", file=cfg)]), payload={"answers": {}}, context=context)
        assert code_of(raised) == code
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=v2([q2("f", "file", file=cfg)]), payload={"answers": {}}, context="claim")
    assert code_of(raised) == "sensitive_disclosure_required"


# --- C7: own/foreign answers, files and profile data ------------------------------------------------------------

def test_c7_a_foreign_owners_file_is_refused_by_the_resolver_and_its_id_is_never_echoed():
    cfg = {"purpose": "stage_form_file", "max_files": 2, "max_bytes_each": 1024}
    schema = v2([q2("f", "file", file=cfg)])
    mine, foreign = 11, 99987

    def resolver(*, question, reference):
        return reference["asset_id"] == mine

    own = validate_submission(schema=schema, context="stage", file_resolver=resolver, payload={
        "answers": {"f": [{"asset_id": mine, "generation": 1, "sha256": SHA}]}})
    assert own.snapshot["answers"][0]["value"] == [{"asset_id": mine, "generation": 1, "sha256": SHA}]
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=schema, context="stage", file_resolver=resolver, payload={
            "answers": {"f": [{"asset_id": mine, "generation": 1, "sha256": SHA},
                              {"asset_id": foreign, "generation": 1, "sha256": SHA}]}})
    assert [str(i) for i in raised.value.detail["fields"]["f"]] == ["This file is unavailable in the current form context."]
    assert str(foreign) not in str(raised.value.detail)


SENSITIVE = {"id": "s", "type": "short_text", "label": "Sensitive", "required": False, "sensitive": True,
             "disclosure": {"organizer": False, "reviewer": False, "judge": False}}


def _projection_world():
    schema = v2([
        q2("plain", disclosure={"organizer": True, "reviewer": False, "judge": False}),
        q2("reviewed", disclosure={"organizer": True, "reviewer": True, "judge": False}),
        dict(SENSITIVE),
    ])
    validated = validate_submission(schema=schema, payload={"answers": {"plain": "p", "reviewed": "r", "s": "secret"}})
    return validated.schema, validated.snapshot


@pytest.mark.parametrize("viewer,expected", [
    ("owner", ["plain", "reviewed", "s"]),
    ("finance", ["s"]),
    ("organizer", ["plain", "reviewed"]),
    ("reviewer", ["reviewed"]),
    ("judge", []),
    ("stranger", []),
])
def test_c7_each_viewer_sees_only_the_answers_their_disclosure_allows(viewer, expected):
    schema, snapshot = _projection_world()
    rows = project_answers(schema, snapshot, viewer=viewer)["answers"]
    assert [row["id"] for row in rows] == expected
    if viewer != "owner":
        assert all(row["value"] != "secret" for row in rows) or viewer == "finance"


def test_c7_withdrawing_live_disclosure_removes_access_without_rewriting_the_historical_snapshot():
    schema, snapshot = _projection_world()
    live = deepcopy(schema)
    for question in live["questions"]:
        if question["id"] == "reviewed":
            question["disclosure"]["reviewer"] = False
    assert [r["id"] for r in project_answers(schema, snapshot, viewer="reviewer", current_schema=live)["answers"]] == []
    assert [r["id"] for r in project_answers(schema, snapshot, viewer="reviewer")["answers"]] == ["reviewed"]
    assert [q["id"] for q in project_schema(schema, viewer="organizer")["questions"]] == ["plain", "reviewed"]


def test_c7_an_invalid_answer_never_echoes_the_submitted_private_value():
    secret = "private@@not-an-email"
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=v2([q2("e", "email")]), payload={"answers": {"e": secret}})
    assert "private" not in str(raised.value.detail)


def test_c7_sensitive_answers_may_not_be_disclosed_to_staff_or_drive_conditions():
    open_sensitive = {**SENSITIVE, "disclosure": {"organizer": True, "reviewer": False, "judge": False}}
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=v2([open_sensitive]), payload={"answers": {}})
    assert code_of(raised) == "sensitive_disclosure_required"
    controlled = q2("c", show_if={"field_id": "s", "op": "eq", "value": "x"})
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=v2([dict(SENSITIVE), controlled]), payload={"answers": {}})
    assert code_of(raised) == "sensitive_condition_forbidden"
