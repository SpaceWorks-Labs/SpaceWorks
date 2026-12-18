"""CX9 WP3 forms cell C4: every documented bound, maximum accepted and one beyond refused with its exact error."""
import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError

from apps.forms_schema.submission import validate_submission
from apps.forms_schema.validation import validate_answers, validate_form_schema
from tests.forms_schema.test_wp3_cells_cx9 import SHA, code_of, legacy, q2, v2


# --- C4: every documented bound, maximum accepted and +1 refused ----------------------------------------------

def test_c4_legacy_fifty_questions_accepted_and_fifty_one_refused_with_the_exact_message():
    ok = [legacy(f"q{i}") for i in range(50)]
    assert len(validate_form_schema(ok)) == 50
    with pytest.raises(DjangoValidationError) as raised:
        validate_form_schema(ok + [legacy("q50")])
    assert raised.value.messages == ["A custom form may contain at most 50 questions."]


@pytest.mark.parametrize("size,accepted", [(50, True), (51, False)])
def test_c4_legacy_option_count_bound(size, accepted):
    schema = [legacy("pick", "single_choice", options=[f"o{i}" for i in range(size)])]
    if accepted:
        assert len(validate_form_schema(schema)[0]["options"]) == 50
    else:
        with pytest.raises(DjangoValidationError) as raised:
            validate_form_schema(schema)
        assert raised.value.messages == ["Question 1 (options): Must contain 1-50 choices."]


@pytest.mark.parametrize("length,accepted", [(200, True), (201, False)])
def test_c4_legacy_label_and_option_length_bounds(length, accepted):
    for schema, field in (([legacy(label="x" * length)], "label"),
                          ([legacy("p", "dropdown", options=["o" * length])], "options")):
        if accepted:
            assert validate_form_schema(schema)
        else:
            with pytest.raises(DjangoValidationError) as raised:
                validate_form_schema(schema)
            assert raised.value.messages[0].startswith(f"Question 1 ({field}): Must contain 1-200 characters.") or \
                raised.value.messages[0].startswith(f"Question 1 ({field}): Every choice must contain 1-200 characters.")


@pytest.mark.parametrize("kind,limit", [("short_text", 500), ("paragraph", 5000)])
def test_c4_legacy_text_answer_bound(kind, limit):
    schema = [legacy("t", kind)]
    assert validate_answers(schema, {"t": "x" * limit})["answers"][0]["value"] == "x" * limit
    with pytest.raises(ValidationError) as raised:
        validate_answers(schema, {"t": "x" * (limit + 1)})
    assert str(raised.value.detail["custom_answers"]["t"]) == f"Must be at most {limit} characters."


def test_c4_v2_fifty_questions_accepted_and_fifty_one_refused():
    ok = [q2(f"q{i}") for i in range(50)]
    assert len(validate_submission(schema=v2(ok), payload={"answers": {}}).visible_question_ids) == 50
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=v2(ok + [q2("q50")]), payload={"answers": {}})
    assert (code_of(raised), str(raised.value.detail["detail"])) == ("invalid_form_schema", "Use at most 50 questions.")


@pytest.mark.parametrize("count,accepted", [(50, True), (51, False)])
def test_c4_v2_option_count_bound(count, accepted):
    options = [{"id": f"o{i}", "label": f"Option {i}"} for i in range(count)]
    schema = v2([q2("pick", "single_choice", options=options)])
    if accepted:
        validate_submission(schema=schema, payload={"answers": {}})
    else:
        with pytest.raises(ValidationError) as raised:
            validate_submission(schema=schema, payload={"answers": {}})
        assert (code_of(raised), str(raised.value.detail["detail"])) == ("invalid_form_schema", "Use 1–50 options.")


@pytest.mark.parametrize("kind,limit", [("short_text", 500), ("long_text", 5000), ("email", 254), ("phone", 32)])
def test_c4_v2_text_answer_upper_bound_is_refused_one_over(kind, limit):
    schema = v2([q2("t", kind)])
    over = "x" * (limit + 1)
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=schema, payload={"answers": {"t": over}})
    assert code_of(raised) == "invalid_answer"
    assert [str(i) for i in raised.value.detail["fields"]["t"]] == [f"Use at most {limit} characters."]


def test_c4_v2_declared_bounds_are_enforced_at_min_max_and_one_beyond():
    schema = v2([q2("n", "number", bounds={"min": 1, "max": 10}), q2("t", "short_text", bounds={"min_length": 2, "max_length": 3})])
    ok = validate_submission(schema=schema, payload={"answers": {"n": 10, "t": "abc"}})
    assert [row["value"] for row in ok.snapshot["answers"]] == [10, "abc"]
    ok = validate_submission(schema=schema, payload={"answers": {"n": 1, "t": "ab"}})
    assert [row["value"] for row in ok.snapshot["answers"]] == [1, "ab"]
    for answers, message in (({"n": 11}, "Number is outside the allowed range."), ({"n": 0}, "Number is outside the allowed range."),
                             ({"t": "abcd"}, "Use at most 3 characters."), ({"t": "a"}, "Answer is too short.")):
        with pytest.raises(ValidationError) as raised:
            validate_submission(schema=schema, payload={"answers": answers})
        assert [str(i) for i in list(raised.value.detail["fields"].values())[0]] == [message]


def test_c4_v2_file_count_bound_and_configuration_limits():
    file_cfg = {"purpose": "stage_form_file", "max_files": 2, "max_bytes_each": 1024}
    schema = v2([q2("f", "file", file=file_cfg)])
    refs = [{"asset_id": i, "generation": 1, "sha256": SHA} for i in (1, 2, 3)]
    with pytest.raises(ValidationError) as raised:
        validate_submission(schema=schema, payload={"answers": {"f": refs}}, context="stage", file_resolver=lambda **_: True)
    assert [str(i) for i in raised.value.detail["fields"]["f"]] == ["Use a bounded array of ready file references."]
    for bad in ({**file_cfg, "max_files": 6}, {**file_cfg, "max_bytes_each": 10_485_761}, {**file_cfg, "max_files": 0}):
        with pytest.raises(ValidationError) as raised:
            validate_submission(schema=v2([q2("f", "file", file=bad)]), payload={"answers": {}}, context="stage")
        assert code_of(raised) == "invalid_form_schema"
    good = {**file_cfg, "max_files": 5, "max_bytes_each": 10_485_760}
    validate_submission(schema=v2([q2("f", "file", file=good)]), payload={"answers": {}}, context="stage")
