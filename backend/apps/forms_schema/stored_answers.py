"""Stored answers in the shape the current form takes, so an edit can start from them.

A version 1 choice was stored as its words, a version 2 choice as an option id.
"""
from .answer_listing import snapshot_rows
from .questions import form_questions, is_versioned

CHOICES = {"single_choice", "dropdown"}


def _chosen(question, value):
    """The option id of a choice stored as words; None when that option is gone."""
    ids = {option["label"]: option["id"] for option in question.get("options") or [] if isinstance(option, dict)}
    if question["type"] in CHOICES and isinstance(value, str):
        return {"option_id": ids[value]} if value in ids else None
    if question["type"] == "multi_choice" and isinstance(value, list):
        kept = [ids[item] for item in value if isinstance(item, str) and item in ids]
        return {"option_ids": kept} if kept else None
    return value


def carried_answers(schema, snapshot):
    """-> {question id: stored answer in the shape the current form takes}; ages are never among them."""
    questions = {question["id"]: question for question in form_questions(schema)}
    values = {}
    for row in snapshot_rows(snapshot):
        question = questions.get(row.get("id"))
        if question is None or "value" not in row:
            continue
        value = _chosen(question, row["value"]) if is_versioned(schema) else row["value"]
        if value is not None:
            values[question["id"]] = value
    return values
