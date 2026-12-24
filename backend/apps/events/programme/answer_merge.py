"""An edit of stored answers changes only what is sent (api-contract-r2 F3).

Answers saved under an earlier version of the form are carried to the current one: a version 1 choice was
stored as its words, a version 2 choice as an option id. An answer sent as `null` is cleared.
"""
import json

from apps.forms_schema.questions import form_questions, is_versioned

CHOICES = {"single_choice", "dropdown"}


def snapshot_rows(snapshot):
    prior = json.loads(snapshot) if isinstance(snapshot, str) else snapshot
    rows = prior.get("answers") if isinstance(prior, dict) else None
    return [row for row in rows or [] if isinstance(row, dict)]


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


def stored_ages(schema, snapshot):
    """-> {question id: stored row} for each age the current form still asks for."""
    current = {question["id"] for question in form_questions(schema) if question.get("type") == "age_at_event"}
    return {row["id"]: row for row in snapshot_rows(snapshot)
            if row.get("type") == "age_at_event" and row.get("id") in current and row.get("derivation_id")}


def kept_ages(schema, snapshot, payload, subject):
    """The stored ages this edit leaves alone: their private birth date is neither read nor written.

    An edit that sends a birth date of its own goes the ordinary way, so one form never holds two of them."""
    from apps.events.answer_derivations.models import EventAnswerDerivation
    from apps.events.answer_derivations.subjects import subject_filter
    births = {question["id"] for question in form_questions(schema) if question.get("type") == "date_of_birth"}
    if births & set(payload.get("answers") or {}):
        return {}
    rows = {qid: row for qid, row in stored_ages(schema, snapshot).items()
            if qid not in (payload.get("derivations") or {})}
    if not rows:
        return {}
    live = set(EventAnswerDerivation.objects.filter(**subject_filter(subject),
               pk__in=[row["derivation_id"] for row in rows.values()]).values_list("pk", flat=True))
    return {qid: row for qid, row in rows.items() if row["derivation_id"] in live}


def with_kept_ages(snapshot, kept, schema, visible_ids):
    """The new snapshot with the untouched ages in their places; an age that is no longer asked drops out."""
    if not kept:
        return snapshot
    rows = {row["id"]: row for row in snapshot["answers"]}
    rows.update({qid: row for qid, row in kept.items() if qid in visible_ids})
    return {**snapshot, "answers": [rows[question["id"]] for question in form_questions(schema)
                                    if question["id"] in rows]}
