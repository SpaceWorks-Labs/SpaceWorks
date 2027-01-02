"""An edit of stored answers changes only what is sent (api-contract-r2 F3).

Answers saved under an earlier version of the form are carried to the current one: a version 1 choice was
stored as its words, a version 2 choice as an option id. An answer sent as `null` is cleared.
"""
from apps.forms_schema.answer_listing import snapshot_rows
from apps.forms_schema.questions import form_questions
from apps.forms_schema.stored_answers import carried_answers

__all__ = ["carried_answers", "kept_ages", "snapshot_rows", "stored_ages", "with_kept_ages"]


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
