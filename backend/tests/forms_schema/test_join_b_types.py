"""JOIN-B: new question types, validators, conditions over them, static blocks and application file questions."""
import pytest
from django.core.exceptions import ValidationError as SchemaError
from rest_framework.exceptions import ValidationError

from apps.forms_schema import validate_answers, validate_form_schema


def form(*questions, **extra):
    return {"schema_version": 2, "form_id": "f", "revision": 1, "questions": list(questions), **extra}


def q(qid, kind, **extra):
    return {"id": qid, "type": kind, "label": qid.title(), "required": extra.pop("required", False), **extra}


SCALE = {"scale": {"min": 1, "max": 5, "min_label": "Bad", "max_label": "Great"}}
GRID = {"grid": {"rows": [{"id": "r1", "label": "Food"}, {"id": "r2", "label": "Venue"}],
                 "columns": [{"id": "good", "label": "Good"}, {"id": "bad", "label": "Bad"}]}}
OPTIONS = {"options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}

VALID = {
    "linear_scale": (SCALE, 3), "rating": ({"scale": {"max": 5}}, 4), "grid_single": (GRID, {"r1": "good"}),
    "grid_multi": (GRID, {"r1": ["good", "bad"]}), "dropdown": (OPTIONS, {"option_id": "a"}),
    "time": ({}, "09:30"), "signature": ({"consent": {"statement": "I agree"}}, {"typed_name": "Ada L", "agreed": True}),
}
INVALID = {
    "linear_scale": (SCALE, 6), "rating": ({"scale": {"max": 5}}, 0), "grid_single": (GRID, {"r1": "nope"}),
    "grid_multi": (GRID, {"r1": ["good", "good"]}), "dropdown": (OPTIONS, {"option_id": "zzz"}),
    "time": ({}, "25:00"), "signature": ({"consent": {"statement": "I agree"}}, {"typed_name": "Ada", "agreed": False}),
}


@pytest.mark.parametrize("kind", sorted(VALID))
def test_each_type_validates_and_round_trips(kind):
    config, value = VALID[kind]
    schema = form(q("x", kind, **config))
    assert validate_form_schema(schema)["questions"][0]["type"] == kind
    snapshot = validate_answers(schema, {"x": value})
    assert snapshot["answers"][0]["value"] == value
    assert validate_answers(schema, {"x": snapshot["answers"][0]["value"]})["answers"][0]["value"] == value


@pytest.mark.parametrize("kind", sorted(INVALID))
def test_each_type_refuses_bad_answers(kind):
    config, value = INVALID[kind]
    with pytest.raises(ValidationError):
        validate_answers(form(q("x", kind, **config)), {"x": value})


@pytest.mark.parametrize("kind", ["linear_scale", "rating", "grid_single", "grid_multi", "signature"])
def test_type_needs_its_config(kind):
    with pytest.raises(SchemaError):
        validate_form_schema(form(q("x", kind)))


def test_config_on_the_wrong_type_is_refused():
    with pytest.raises(SchemaError):
        validate_form_schema(form(q("x", "short_text", **SCALE)))


def test_scale_limits_and_zero_start():
    assert validate_answers(form(q("x", "linear_scale", scale={"min": 0, "max": 10})), {"x": 0})
    for bad in ({"min": 2, "max": 5}, {"min": 1, "max": 11}, {"min": 1, "max": 1}):
        with pytest.raises(SchemaError):
            validate_form_schema(form(q("x", "linear_scale", scale=bad)))
    with pytest.raises(SchemaError):
        validate_form_schema(form(q("x", "rating", scale={"max": 2})))


def test_grid_rules():
    strict = {"grid": {**GRID["grid"], "require_each_row": True}}
    schema = form(q("x", "grid_single", **strict))
    with pytest.raises(ValidationError):
        validate_answers(schema, {"x": {"r1": "good"}})
    assert validate_answers(schema, {"x": {"r1": "good", "r2": "bad"}})
    with pytest.raises(SchemaError):
        validate_form_schema(form(q("x", "grid_single", grid={"rows": [], "columns": GRID["grid"]["columns"]})))
    optional = form(q("x", "grid_single", **GRID))
    assert validate_answers(optional, {})["answers"] == []


def test_required_signature_and_unanswered_grid():
    with pytest.raises(ValidationError):
        validate_answers(form(q("x", "signature", required=True, consent={"statement": "ok"})), {})
    with pytest.raises(ValidationError):
        validate_answers(form(q("x", "grid_multi", required=True, **GRID)), {"x": {}})


def test_pattern_validator_server_side():
    schema = form(q("x", "short_text", pattern="^[A-Z]{3}-[0-9]{3}$", pattern_message="Use ABC-123"))
    assert validate_answers(schema, {"x": "ABC-123"})
    with pytest.raises(ValidationError) as caught:
        validate_answers(schema, {"x": "abc-123"})
    assert "Use ABC-123" in str(caught.value.detail)


@pytest.mark.parametrize("pattern", ["(a+)+$", r"(a)\1", "(?=a)a", "(", "", "x" * 201, "(.*a){5}*"])
def test_dangerous_or_broken_patterns_are_refused(pattern):
    with pytest.raises(SchemaError):
        validate_form_schema(form(q("x", "short_text", pattern=pattern)))


def test_pattern_only_on_text_types_and_length_bounds_still_apply():
    with pytest.raises(SchemaError):
        validate_form_schema(form(q("x", "number", pattern="1")))
    schema = form(q("x", "long_text", bounds={"min_length": 3, "max_length": 5}))
    for bad in ("ab", "abcdef"):
        with pytest.raises(ValidationError):
            validate_answers(schema, {"x": bad})
    assert validate_answers(schema, {"x": "abcd"})


def test_number_min_max_still_enforced():
    schema = form(q("x", "number", bounds={"min": 1, "max": 3}))
    for bad in (0, 4):
        with pytest.raises(ValidationError):
            validate_answers(schema, {"x": bad})


def test_conditions_over_new_types():
    schema = form(
        q("rate", "rating", scale={"max": 5}),
        q("why", "long_text", show_if={"field_id": "rate", "op": "lte", "value": 2}),
        q("tz", "time"),
        q("late", "short_text", show_if={"field_id": "tz", "op": "gte", "value": "18:00"}),
        q("pick", "dropdown", **OPTIONS),
        q("then", "short_text", show_if={"field_id": "pick", "op": "eq", "value": "b"}),
    )
    validate_form_schema(schema)
    low = validate_answers(schema, {"rate": 1, "why": "slow", "pick": {"option_id": "b"}, "then": "yes"})
    assert {row["id"] for row in low["answers"]} == {"rate", "why", "pick", "then"}
    assert "why" not in {r["id"] for r in validate_answers(schema, {"rate": 5, "why": "ignored"})["answers"]}
    assert "late" in {r["id"] for r in validate_answers(schema, {"tz": "19:00", "late": "x"})["answers"]}
    assert "late" not in {r["id"] for r in validate_answers(schema, {"tz": "09:00", "late": "x"})["answers"]}


def test_conditions_refuse_grid_signature_and_bad_ordering():
    base = [q("g", "grid_single", **GRID), q("s", "signature", consent={"statement": "ok"}),
            q("n", "number"), q("t", "short_text")]
    for source in ("g", "s"):
        with pytest.raises(SchemaError):
            validate_form_schema(form(*base, q("late", "short_text", show_if={"field_id": source, "op": "is_set"})))
    with pytest.raises(SchemaError):
        validate_form_schema(form(*base, q("late", "short_text", show_if={"field_id": "t", "op": "gt", "value": 1})))
    with pytest.raises(SchemaError):
        validate_form_schema(form(*base, q("late", "short_text", show_if={"field_id": "n", "op": "gt", "value": "x"})))


def test_legacy_v2_forms_are_unchanged():
    old = form(q("a", "single_choice", **OPTIONS, required=True),
               q("b", "number", show_if={"field_id": "a", "op": "eq", "value": "a"}))
    assert validate_form_schema(old)["questions"][1]["show_if"]["op"] == "eq"
    assert validate_answers(old, {"a": {"option_id": "a"}, "b": 4})["answers"][1]["value"] == 4


def test_static_blocks_description_image_and_page_break():
    sections = [
        {"id": "intro", "before": "a", "heading": "About", "page_break": True},
        {"id": "note", "before": "a", "kind": "description", "body": "Read this first."},
        {"id": "pic", "before": "a", "kind": "image", "image_url": "https://example.com/x.png", "alt": "Map"},
    ]
    result = validate_form_schema(form(q("a", "short_text"), sections=sections))
    assert [s.get("kind", "heading") for s in result["sections"]] == ["heading", "description", "image"]
    bad = [
        {"id": "pic", "before": "a", "kind": "image", "image_url": "http://example.com/x.png", "alt": "Map"},
        {"id": "pic", "before": "a", "kind": "image", "image_url": "https://example.com/x.png"},
        {"id": "pic", "before": "a", "kind": "image", "image_url": "https://u:p@example.com/x.png", "alt": "m"},
        {"id": "n", "before": "a", "kind": "description"},
        {"id": "n", "before": "a", "kind": "video", "heading": "x"},
        {"id": "n", "before": "a", "kind": "description", "body": "x", "page_break": True},
    ]
    for block in bad:
        with pytest.raises(SchemaError):
            validate_form_schema(form(q("a", "short_text"), sections=[block]))


def test_blocks_are_never_questions():
    from apps.forms_schema.schema_items_static import schema_items
    schema = validate_form_schema(form(q("a", "short_text"), sections=[
        {"id": "note", "before": "a", "kind": "description", "body": "Hi"}]))
    assert [i["kind"] for i in schema_items(schema)] == ["section", "question"]
    with pytest.raises(ValidationError):
        validate_answers(schema, {"note": "x"})


FILE = {"purpose": "application_form_file", "max_files": 2, "max_bytes_each": 1_048_576, "mime_types": ["application/pdf"]}


def test_application_file_question_needs_application_context_and_sensitive():
    schema = form(q("id_doc", "file", file=FILE, sensitive=True, disclosure={"organizer": False, "reviewer": False, "judge": False}))
    assert validate_form_schema(schema, context="application")
    with pytest.raises(SchemaError):
        validate_form_schema(schema)  # no context: a file question has no provider
    with pytest.raises(SchemaError):
        validate_form_schema(schema, context="stage")
    with pytest.raises(SchemaError):
        validate_form_schema(form(q("id_doc", "file", file=FILE)), context="application")  # must be sensitive
    with pytest.raises(SchemaError):
        validate_form_schema(schema, context="quiz")


@pytest.mark.parametrize("mime", [["text/html"], [], ["application/pdf", "application/pdf"], "pdf"])
def test_file_mime_allow_list_is_closed(mime):
    bad = form(q("d", "file", file={**FILE, "mime_types": mime}, sensitive=True,
                disclosure={"organizer": False, "reviewer": False, "judge": False}))
    with pytest.raises(SchemaError):
        validate_form_schema(bad, context="application")


def test_application_file_answers_go_through_the_resolver():
    schema = form(q("d", "file", file=FILE, sensitive=True, required=True,
                    disclosure={"organizer": False, "reviewer": False, "judge": False}))
    ref = {"asset_id": 1, "generation": 1, "sha256": "a" * 64}
    from apps.forms_schema import validate_submission
    ok = validate_submission(schema=schema, payload={"answers": {"d": [ref]}}, context="application",
                             file_resolver=lambda **kw: True)
    assert ok.snapshot["answers"][0]["value"] == [ref]
    with pytest.raises(ValidationError):
        validate_submission(schema=schema, payload={"answers": {"d": [ref]}}, context="application",
                            file_resolver=lambda **kw: False)
    with pytest.raises(ValidationError):
        validate_submission(schema=schema, payload={"answers": {"d": [ref]}}, context="application")
    with pytest.raises(ValidationError):  # more files than the question allows
        validate_submission(schema=schema, payload={"answers": {"d": [
            {**ref, "asset_id": i} for i in (1, 2, 3)]}}, context="application", file_resolver=lambda **kw: True)
